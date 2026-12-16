"""
Lectura de extractos bancarios en PDF con IA.

Flujo:
  1. Se recibe el PDF y se calcula su huella SHA-256 (si ya se procesó, se devuelve sin llamar a la IA).
  2. pdfplumber extrae el texto del PDF.
  3. Gemini convierte ese texto en un JSON con un esquema fijo (Pydantic), sea cual sea el banco.
  4. Se concilia: saldo inicial + suma de movimientos debe ser igual al saldo final.
  5. Se guarda el extracto y sus movimientos en la base de datos.
"""
import hashlib
import io
from collections import Counter, defaultdict
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional

import pdfplumber
from flask import Blueprint, current_app, jsonify, request
from flask_cors import CORS
from google.genai import types
from pydantic import BaseModel, Field, ValidationError

from sqlalchemy import func

from api.models import db, Statement, Transaction, Wallet
from api.routes import token_required, get_client, GEMINI_MODEL

statements_api = Blueprint('statements_api', __name__)
CORS(statements_api)

MAX_PDF_BYTES = 5 * 1024 * 1024          # 5 MB
MAX_TEXT_CHARS = 60_000                  # límite de texto que se envía a la IA
TOLERANCIA = Decimal("0.01")             # margen de redondeo permitido al conciliar
GEMINI_TIMEOUT_MS = 120_000              # tiempo máximo de espera a la IA (2 minutos)


# ── ESQUEMA QUE DEBE DEVOLVER LA IA ──────────────────────────────────────────

class MovimientoIA(BaseModel):
    fecha: date = Field(description="Fecha del movimiento en formato YYYY-MM-DD")
    concepto: str = Field(description="Concepto o descripción tal como aparece en el extracto")
    importe: float = Field(description="Importe con signo: negativo si es un gasto/cargo, positivo si es un ingreso/abono")
    saldo: Optional[float] = Field(default=None, description="Saldo de la cuenta justo después de este movimiento, "
                                                             "si el extracto lo muestra en la línea; null si no aparece")


class ExtractoIA(BaseModel):
    banco: Optional[str] = Field(default=None, description="Nombre del banco si aparece")
    fecha_inicio: Optional[date] = Field(default=None, description="Inicio del periodo del extracto")
    fecha_fin: Optional[date] = Field(default=None, description="Fin del periodo del extracto")
    saldo_inicial: Optional[float] = Field(default=None, description="Saldo al inicio del periodo; null si no aparece")
    saldo_final: Optional[float] = Field(default=None, description="Saldo al final del periodo; null si no aparece")
    movimientos: list[MovimientoIA]


PROMPT = """Eres un sistema que extrae datos de extractos bancarios españoles.
Recibirás el TEXTO de un extracto en PDF. Cada banco usa un formato distinto.

REGLAS:
- Usa SOLO la información del texto. No inventes movimientos, importes ni saldos.
- Cada movimiento lleva su importe CON SIGNO: negativo para gastos/cargos, positivo para ingresos/abonos.
- Una compra puede ser un ingreso si es una devolución o reembolso: fíjate en el saldo, no solo en el concepto.
- Si cada línea muestra el saldo resultante tras el movimiento, devuélvelo en "saldo"; si no, null.
- Devuelve los movimientos en el MISMO ORDEN en que aparecen en el extracto.
- Los importes españoles usan coma decimal ("1.234,56"): conviértelos a número (1234.56).
- Si el saldo inicial o final no aparece claramente, devuélvelo como null.
- No incluyas líneas de saldo, totales ni cabeceras como movimientos.
- Fechas en formato YYYY-MM-DD. Si el año no aparece en la línea, dedúcelo del periodo del extracto.

TEXTO DEL EXTRACTO:
"""


# ── PASOS DEL PROCESO ────────────────────────────────────────────────────────

def calcular_hash(pdf_bytes: bytes) -> str:
    return hashlib.sha256(pdf_bytes).hexdigest()


def extraer_texto(pdf_bytes: bytes) -> str:
    """Extrae el texto de todas las páginas del PDF."""
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        paginas = [page.extract_text() or "" for page in pdf.pages]
    return "\n".join(paginas).strip()


def leer_con_ia(texto: str, client=None) -> ExtractoIA:
    """Pide a Gemini el extracto en JSON con el esquema ExtractoIA y lo valida con Pydantic."""
    client = client or get_client()
    response = client.models.generate_content(
        model=GEMINI_MODEL,
        contents=PROMPT + texto[:MAX_TEXT_CHARS],
        config={
            "response_mime_type": "application/json",
            "response_schema": ExtractoIA,
            "temperature": 0,
            # Copiar movimientos no requiere razonar: pensar poco reduce el tiempo a la mitad
            "thinking_config": types.ThinkingConfig(thinking_level="low"),
            # Si Gemini se cuelga, cortamos en vez de dejar la petición esperando para siempre
            "http_options": types.HttpOptions(timeout=GEMINI_TIMEOUT_MS),
        },
    )
    # Validamos nosotros el JSON: no nos fiamos de que la IA respete el esquema
    return ExtractoIA.model_validate_json(response.text)


def a_decimal(valor) -> Optional[Decimal]:
    if valor is None:
        return None
    return Decimal(str(valor)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def conciliar(saldo_inicial, saldo_final, importes) -> tuple[str, Optional[Decimal]]:
    """
    Comprueba que saldo_inicial + suma(importes) == saldo_final.
    Devuelve (estado, diferencia) con estado "cuadra", "no_cuadra" o "sin_saldos".
    """
    if saldo_inicial is None or saldo_final is None:
        return "sin_saldos", None
    esperado = a_decimal(saldo_inicial) + sum((a_decimal(i) for i in importes), Decimal("0"))
    diferencia = (a_decimal(saldo_final) - esperado).quantize(Decimal("0.01"))
    estado = "cuadra" if abs(diferencia) <= TOLERANCIA else "no_cuadra"
    return estado, diferencia


def corregir_signos(saldo_inicial, movimientos: list) -> int:
    """
    Al pasar el PDF a texto se pierden las columnas "entrada/salida" y la IA puede equivocarse
    de signo (p. ej. una devolución de Amazon leída como compra). Si el extracto trae el saldo
    tras cada movimiento, lo comprobamos con aritmética: si saldo_anterior - importe cuadra con
    el saldo y saldo_anterior + importe no, el signo estaba al revés y lo corregimos.
    Modifica los movimientos en el sitio y devuelve cuántos signos se corrigieron.
    """
    anterior = a_decimal(saldo_inicial)
    corregidos = 0
    for m in movimientos:
        saldo = a_decimal(m.saldo)
        importe = a_decimal(m.importe)
        if anterior is not None and saldo is not None:
            cuadra_asi = abs(anterior + importe - saldo) <= TOLERANCIA
            cuadra_al_reves = abs(anterior - importe - saldo) <= TOLERANCIA
            if cuadra_al_reves and not cuadra_asi:
                m.importe = -m.importe
                corregidos += 1
        # Sin saldo en la línea seguimos la cuenta con el importe (si sabemos de dónde partimos)
        if saldo is not None:
            anterior = saldo
        elif anterior is not None:
            anterior = anterior + a_decimal(m.importe)
    return corregidos


def sincronizar_cartera(statement: Statement) -> Optional[dict]:
    """
    Pone el saldo final del extracto como liquidez del banco en la cartera (lo crea si no existe).
    No hace nada si el extracto no trae banco o saldo final, o si ya hay un extracto MÁS RECIENTE
    de ese banco (subir un mes antiguo no debe pisar el saldo actual).
    Devuelve {"bank_name", "liquidity", "created"} o None si no se tocó la cartera.
    """
    if not statement.bank_name or statement.closing_balance is None:
        return None
    nombre = statement.bank_name.strip()

    if statement.period_end is not None:
        hay_mas_reciente = (Statement.query
                            .filter(Statement.user_id == statement.user_id,
                                    func.lower(Statement.bank_name) == nombre.lower(),
                                    Statement.id != statement.id,
                                    Statement.period_end > statement.period_end)
                            .first())
    else:
        # Sin fecha de fin no sabemos si es el último: solo actualizamos si es el único de ese banco
        hay_mas_reciente = (Statement.query
                            .filter(Statement.user_id == statement.user_id,
                                    func.lower(Statement.bank_name) == nombre.lower(),
                                    Statement.id != statement.id)
                            .first())
    if hay_mas_reciente:
        return None

    banco = (Wallet.query
             .filter(Wallet.user_id == statement.user_id, func.lower(Wallet.bank_name) == nombre.lower())
             .first())
    creado = banco is None
    if creado:
        banco = Wallet(user_id=statement.user_id, bank_name=nombre[:80])
        db.session.add(banco)
    banco.liquidity = float(statement.closing_balance)
    return {"bank_name": banco.bank_name, "liquidity": banco.liquidity, "created": creado}


def movimientos_sin_duplicar(extractos: list) -> list:
    """
    Junta los movimientos de varios extractos sin contar dos veces los que se solapan
    (p. ej. un extracto mensual y otro trimestral del mismo banco). Un movimiento se
    considera el mismo si coinciden banco, fecha, concepto e importe; dentro de un mismo
    extracto se respetan los repetidos legítimos (dos cafés iguales el mismo día).
    """
    vistos = Counter()
    resultado = []
    for st in extractos:
        en_este = Counter()
        for t in st.transactions:
            clave = ((st.bank_name or "").lower(), t.date, t.description.strip().lower(), t.amount)
            en_este[clave] += 1
            if en_este[clave] > vistos[clave]:
                vistos[clave] = en_este[clave]
                resultado.append((st, t))
    return resultado


def serie_de_saldo(statement: Statement) -> list:
    """Saldo al cierre de cada día del extracto, partiendo del saldo inicial (o deducido del final)."""
    movs = sorted(statement.transactions, key=lambda t: t.date)
    if not movs:
        return []
    total = sum((t.amount for t in movs), Decimal("0"))
    if statement.opening_balance is not None:
        saldo = statement.opening_balance
    elif statement.closing_balance is not None:
        saldo = statement.closing_balance - total
    else:
        return []

    inicio = statement.period_start or movs[0].date
    serie = [{"date": inicio.isoformat(), "balance": float(saldo)}]
    por_dia = defaultdict(Decimal)
    for t in movs:
        por_dia[t.date] += t.amount
    for dia in sorted(por_dia):
        saldo += por_dia[dia]
        if dia == inicio:
            serie[0]["balance"] = float(saldo)
        else:
            serie.append({"date": dia.isoformat(), "balance": float(saldo)})
    return serie


def totales(movimientos) -> dict:
    ingresos = sum((t.amount for t in movimientos if t.amount >= 0), Decimal("0"))
    gastos = sum((-t.amount for t in movimientos if t.amount < 0), Decimal("0"))
    return {"income": float(ingresos), "expenses": float(gastos), "net": float(ingresos - gastos)}


# ── ENDPOINTS ────────────────────────────────────────────────────────────────

@statements_api.route('/statements', methods=['POST'])
@token_required
def subir_extracto(current_user):
    archivo = request.files.get("file")
    if archivo is None or archivo.filename == "":
        return jsonify({"error": "Adjunta el extracto en PDF en el campo 'file'"}), 400

    pdf_bytes = archivo.read()
    if len(pdf_bytes) > MAX_PDF_BYTES:
        return jsonify({"error": "El PDF supera el tamaño máximo de 5 MB"}), 413
    if not pdf_bytes.startswith(b"%PDF"):
        return jsonify({"error": "El archivo no es un PDF válido"}), 400

    # Caché por huella del archivo: el mismo PDF no se vuelve a procesar
    file_hash = calcular_hash(pdf_bytes)
    existente = Statement.query.filter_by(user_id=current_user.id, file_hash=file_hash).first()
    if existente:
        return jsonify({"cached": True, "statement": existente.serialize()}), 200

    try:
        texto = extraer_texto(pdf_bytes)
    except Exception:
        return jsonify({"error": "No se pudo leer el PDF"}), 400
    if not texto:
        return jsonify({"error": "El PDF no contiene texto (¿es un escaneo/imagen?)"}), 422

    try:
        extracto = leer_con_ia(texto)
    except ValidationError:
        return jsonify({"error": "La IA devolvió datos con un formato no válido. Inténtalo de nuevo."}), 502
    except Exception:
        # El detalle técnico va al log del servidor; al usuario, un mensaje claro
        current_app.logger.exception("Fallo al leer el extracto con Gemini")
        return jsonify({"error": "No se pudo analizar el extracto en este momento. Inténtalo de nuevo en unos minutos."}), 502

    corregidos = corregir_signos(extracto.saldo_inicial, extracto.movimientos)
    if corregidos:
        current_app.logger.info("Extracto: %s signo(s) corregido(s) con el saldo de cada línea", corregidos)

    estado, diferencia = conciliar(extracto.saldo_inicial, extracto.saldo_final,
                                   [m.importe for m in extracto.movimientos])

    statement = Statement(
        user_id=current_user.id,
        file_hash=file_hash,
        file_name=archivo.filename[:255],
        bank_name=(extracto.banco or None),
        period_start=extracto.fecha_inicio,
        period_end=extracto.fecha_fin,
        opening_balance=a_decimal(extracto.saldo_inicial),
        closing_balance=a_decimal(extracto.saldo_final),
        reconciliation_status=estado,
        difference=diferencia,
        transactions=[
            Transaction(date=m.fecha, description=m.concepto[:255], amount=a_decimal(m.importe))
            for m in extracto.movimientos
        ],
    )
    db.session.add(statement)
    try:
        db.session.flush()   # asigna id al extracto antes de comparar con los demás
        cartera = sincronizar_cartera(statement)
        db.session.commit()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Fallo al guardar el extracto")
        return jsonify({"error": "No se pudo guardar el extracto"}), 500

    return jsonify({"cached": False, "statement": statement.serialize(), "wallet": cartera}), 201


@statements_api.route('/statements', methods=['GET'])
@token_required
def listar_extractos(current_user):
    extractos = (Statement.query.filter_by(user_id=current_user.id)
                 .order_by(Statement.created_at.desc()).all())
    return jsonify([s.serialize() for s in extractos]), 200


@statements_api.route('/statements/summary', methods=['GET'])
@token_required
def resumen_extractos(current_user):
    """Resumen para la cartera: último periodo, evolución del saldo, meses, últimos y mayores gastos."""
    extractos = Statement.query.filter_by(user_id=current_user.id).all()
    if not extractos:
        return jsonify({"has_data": False, "statements_count": 0}), 200

    # El último extracto es el de fecha de fin más reciente (o el último subido si no la tiene)
    ultimo = max(extractos, key=lambda s: (s.period_end or date.min, s.created_at or datetime.min))
    todos = movimientos_sin_duplicar(sorted(extractos, key=lambda s: s.created_at or datetime.min))

    por_mes = defaultdict(list)
    for _, t in todos:
        por_mes[t.date.strftime("%Y-%m")].append(t)
    meses = [{"month": mes, **totales(movs)} for mes, movs in sorted(por_mes.items())][-12:]

    def con_banco(st, t):
        return {**t.serialize(), "bank_name": st.bank_name}

    recientes = sorted(todos, key=lambda par: (par[1].date, par[1].id), reverse=True)[:8]
    mayores_gastos = sorted((t for t in ultimo.transactions if t.amount < 0), key=lambda t: t.amount)[:5]

    return jsonify({
        "has_data": True,
        "statements_count": len(extractos),
        "latest": {
            "statement_id": ultimo.id,
            "bank_name": ultimo.bank_name,
            "period_start": ultimo.period_start.isoformat() if ultimo.period_start else None,
            "period_end": ultimo.period_end.isoformat() if ultimo.period_end else None,
            "opening_balance": float(ultimo.opening_balance) if ultimo.opening_balance is not None else None,
            "closing_balance": float(ultimo.closing_balance) if ultimo.closing_balance is not None else None,
            "reconciliation_status": ultimo.reconciliation_status,
            **totales(ultimo.transactions),
        },
        "balance_series": serie_de_saldo(ultimo),
        "monthly": meses,
        "recent": [con_banco(st, t) for st, t in recientes],
        "top_expenses": [con_banco(ultimo, t) for t in mayores_gastos],
    }), 200


@statements_api.route('/statements/<int:statement_id>', methods=['DELETE'])
@token_required
def borrar_extracto(current_user, statement_id):
    statement = Statement.query.filter_by(id=statement_id, user_id=current_user.id).first()
    if not statement:
        return jsonify({"error": "Extracto no encontrado"}), 404
    db.session.delete(statement)
    db.session.commit()
    return jsonify({"message": "Extracto eliminado"}), 200
