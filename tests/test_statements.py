"""Tests de la lectura de extractos bancarios en PDF (sin llamar a la API real de Gemini)."""
import io
import json
from decimal import Decimal
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from api import statements
from conftest import crear_usuario_y_token


# Extracto de ejemplo INVENTADO (nunca usar datos bancarios reales en el repo)
EXTRACTO_OK = {
    "banco": "Banco Ejemplo",
    "fecha_inicio": "2026-10-01",
    "fecha_fin": "2026-10-31",
    "saldo_inicial": 1500.00,
    "saldo_final": 1982.65,
    "movimientos": [
        {"fecha": "2026-10-01", "concepto": "NOMINA OCTUBRE", "importe": 1250.00},
        {"fecha": "2026-10-03", "concepto": "ALQUILER", "importe": -650.00},
        {"fecha": "2026-10-10", "concepto": "SUPERMERCADO", "importe": -87.35},
        {"fecha": "2026-10-15", "concepto": "BIZUM RECIBIDO", "importe": 20.00},
        {"fecha": "2026-10-20", "concepto": "RECIBO LUZ", "importe": -50.00},
    ],
}


def pdf_minimo(texto: str) -> bytes:
    """Genera un PDF real de una página con el texto dado (para probar pdfplumber sin librerías extra)."""
    stream = f"BT /F1 12 Tf 72 720 Td ({texto}) Tj ET".encode()
    objetos = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    salida = io.BytesIO()
    salida.write(b"%PDF-1.4\n")
    offsets = []
    for i, obj in enumerate(objetos, start=1):
        offsets.append(salida.tell())
        salida.write(f"{i} 0 obj\n".encode() + obj + b"\nendobj\n")
    inicio_xref = salida.tell()
    salida.write(f"xref\n0 {len(objetos) + 1}\n0000000000 65535 f \n".encode())
    for off in offsets:
        salida.write(f"{off:010d} 00000 n \n".encode())
    salida.write(f"trailer\n<< /Size {len(objetos) + 1} /Root 1 0 R >>\nstartxref\n{inicio_xref}\n%%EOF".encode())
    return salida.getvalue()


class ClienteFalso:
    """Imita client.models.generate_content devolviendo un JSON fijo y cuenta las llamadas."""
    def __init__(self, respuesta: str):
        self.respuesta = respuesta
        self.llamadas = 0
        self.models = self

    def generate_content(self, **kwargs):
        self.llamadas += 1
        self.ultimo_config = kwargs.get("config")
        return SimpleNamespace(text=self.respuesta)


# ── Conciliación ─────────────────────────────────────────────────────────────

def test_conciliar_cuadra():
    importes = [m["importe"] for m in EXTRACTO_OK["movimientos"]]
    estado, diferencia = statements.conciliar(1500.00, 1982.65, importes)
    assert estado == "cuadra"
    assert diferencia == Decimal("0.00")


def test_conciliar_detecta_movimiento_que_falta():
    importes = [m["importe"] for m in EXTRACTO_OK["movimientos"][:-1]]  # falta el recibo de luz
    estado, diferencia = statements.conciliar(1500.00, 1982.65, importes)
    assert estado == "no_cuadra"
    assert diferencia == Decimal("-50.00")


def movs(*filas):
    return [statements.MovimientoIA(fecha="2026-10-01", concepto=c, importe=i, saldo=s) for c, i, s in filas]


def test_corregir_signos_arregla_una_devolucion_leida_como_gasto():
    # El saldo SUBE de 100 a 107,98: era una devolución, pero la IA la puso en negativo
    movimientos = movs(("SUPER", -21.00, 79.00), ("AMAZON DEVOLUCION", -7.98, 86.98), ("CAFE", -1.98, 85.00))
    assert statements.corregir_signos(100.00, movimientos) == 1
    assert [m.importe for m in movimientos] == [-21.00, 7.98, -1.98]
    assert statements.conciliar(100.00, 85.00, [m.importe for m in movimientos])[0] == "cuadra"


def test_corregir_signos_no_toca_nada_si_ya_cuadra_o_no_hay_saldos():
    bien = movs(("NOMINA", 1000.00, 1100.00), ("ALQUILER", -600.00, 500.00))
    assert statements.corregir_signos(100.00, bien) == 0
    sin_saldo = movs(("NOMINA", 1000.00, None), ("ALQUILER", 600.00, None))
    assert statements.corregir_signos(100.00, sin_saldo) == 0
    assert [m.importe for m in sin_saldo] == [1000.00, 600.00]


def test_subir_extracto_corrige_signos_antes_de_conciliar(client, token, ia_falsa):
    con_error = json.loads(json.dumps(EXTRACTO_OK))
    saldo = 1500.00
    for m in con_error["movimientos"]:
        saldo = round(saldo + m["importe"], 2)
        m["saldo"] = saldo
    con_error["movimientos"][3]["importe"] = -20.00    # el Bizum recibido, leído como gasto
    ia_falsa.respuesta = json.dumps(con_error)
    datos = subir(client, token, pdf_minimo("EXTRACTO OCTUBRE")).get_json()["statement"]
    assert datos["reconciliation_status"] == "cuadra"
    assert datos["transactions"][3]["amount"] == 20.00


def test_conciliar_sin_saldos():
    assert statements.conciliar(None, 100, [10]) == ("sin_saldos", None)


def test_conciliar_no_pierde_centimos_con_floats():
    # 0.1 + 0.2 en float da 0.30000000000000004; con Decimal debe cuadrar exacto
    estado, diferencia = statements.conciliar(0, 0.30, [0.1, 0.2])
    assert estado == "cuadra"
    assert diferencia == Decimal("0.00")


# ── Lectura del PDF y de la IA ───────────────────────────────────────────────

def test_extraer_texto_de_un_pdf_real():
    pdf = pdf_minimo("SALDO INICIAL 1.500,00")
    assert "SALDO INICIAL 1.500,00" in statements.extraer_texto(pdf)


def test_leer_con_ia_valida_y_pide_json_con_esquema():
    falso = ClienteFalso(json.dumps(EXTRACTO_OK))
    extracto = statements.leer_con_ia("texto del extracto", client=falso)
    assert extracto.banco == "Banco Ejemplo"
    assert len(extracto.movimientos) == 5
    assert falso.ultimo_config["response_mime_type"] == "application/json"
    assert falso.ultimo_config["response_schema"] is statements.ExtractoIA


def test_leer_con_ia_rechaza_respuesta_mal_formada():
    falso = ClienteFalso(json.dumps({"movimientos": [{"fecha": "ayer", "concepto": "X", "importe": "mucho"}]}))
    with pytest.raises(ValidationError):
        statements.leer_con_ia("texto", client=falso)


# ── Endpoint /api/statements ─────────────────────────────────────────────────

@pytest.fixture()
def ia_falsa(monkeypatch):
    falso = ClienteFalso(json.dumps(EXTRACTO_OK))
    monkeypatch.setattr(statements, "get_client", lambda: falso)
    return falso


def subir(client, token, pdf_bytes, nombre="extracto.pdf"):
    return client.post(
        "/api/statements",
        headers={"Authorization": f"Bearer {token}"},
        data={"file": (io.BytesIO(pdf_bytes), nombre)},
        content_type="multipart/form-data",
    )


def test_subir_extracto_guarda_movimientos_y_concilia(client, token, ia_falsa):
    res = subir(client, token, pdf_minimo("EXTRACTO OCTUBRE"))
    assert res.status_code == 201
    datos = res.get_json()["statement"]
    assert datos["reconciliation_status"] == "cuadra"
    assert len(datos["transactions"]) == 5
    gastos = [t for t in datos["transactions"] if t["type"] == "gasto"]
    assert len(gastos) == 3


def test_mismo_pdf_no_vuelve_a_llamar_a_la_ia(client, token, ia_falsa):
    pdf = pdf_minimo("EXTRACTO OCTUBRE")
    subir(client, token, pdf)
    res = subir(client, token, pdf)
    assert res.status_code == 200
    assert res.get_json()["cached"] is True
    assert ia_falsa.llamadas == 1


def test_rechaza_archivos_que_no_son_pdf(client, token, ia_falsa):
    res = subir(client, token, b"hola, no soy un pdf", nombre="falso.pdf")
    assert res.status_code == 400
    assert ia_falsa.llamadas == 0


def test_requiere_token(client):
    res = client.post("/api/statements")
    assert res.status_code == 401


def test_cada_usuario_solo_ve_sus_extractos(client, token, ia_falsa):
    subir(client, token, pdf_minimo("EXTRACTO OCTUBRE"))
    otro_token = crear_usuario_y_token(client, email="luis@example.com")
    res = client.get("/api/statements", headers={"Authorization": f"Bearer {otro_token}"})
    assert res.status_code == 200
    assert res.get_json() == []


# ── Sincronización con la cartera ────────────────────────────────────────────

# Mes anterior (septiembre) del mismo banco, también inventado
EXTRACTO_SEPTIEMBRE = {
    "banco": "Banco Ejemplo",
    "fecha_inicio": "2026-09-01",
    "fecha_fin": "2026-09-30",
    "saldo_inicial": 1400.00,
    "saldo_final": 1500.00,
    "movimientos": [
        {"fecha": "2026-09-01", "concepto": "NOMINA SEPTIEMBRE", "importe": 1250.00},
        {"fecha": "2026-09-03", "concepto": "ALQUILER", "importe": -650.00},
        {"fecha": "2026-09-12", "concepto": "SUPERMERCADO", "importe": -500.00},
    ],
}


def cartera(client, token):
    return client.get("/api/wallet", headers={"Authorization": f"Bearer {token}"}).get_json()


def test_subir_extracto_crea_el_banco_en_la_cartera_con_el_saldo_final(client, token, ia_falsa):
    res = subir(client, token, pdf_minimo("EXTRACTO OCTUBRE"))
    assert res.get_json()["wallet"] == {"bank_name": "Banco Ejemplo", "liquidity": 1982.65, "created": True}
    assert [(b["bank_name"], b["liquidity"]) for b in cartera(client, token)] == [("Banco Ejemplo", 1982.65)]


def test_actualiza_el_banco_existente_sin_duplicarlo(client, token, ia_falsa):
    client.post("/api/wallet", headers={"Authorization": f"Bearer {token}"},
                json={"bank_name": "banco ejemplo", "liquidity": 10})   # escrito a mano, en minúsculas
    res = subir(client, token, pdf_minimo("EXTRACTO OCTUBRE"))
    assert res.get_json()["wallet"]["created"] is False
    bancos = cartera(client, token)
    assert len(bancos) == 1
    assert bancos[0]["liquidity"] == 1982.65


def test_un_extracto_antiguo_no_pisa_el_saldo_actual(client, token, ia_falsa):
    subir(client, token, pdf_minimo("EXTRACTO OCTUBRE"))
    ia_falsa.respuesta = json.dumps(EXTRACTO_SEPTIEMBRE)
    res = subir(client, token, pdf_minimo("EXTRACTO SEPTIEMBRE"))
    assert res.get_json()["wallet"] is None
    assert cartera(client, token)[0]["liquidity"] == 1982.65


def test_sin_banco_o_sin_saldo_final_no_toca_la_cartera(client, token, ia_falsa):
    ia_falsa.respuesta = json.dumps({**EXTRACTO_OK, "saldo_final": None})
    res = subir(client, token, pdf_minimo("EXTRACTO OCTUBRE"))
    assert res.get_json()["wallet"] is None
    assert cartera(client, token) == []


# ── Resumen para la cartera ──────────────────────────────────────────────────

def resumen(client, token):
    res = client.get("/api/statements/summary", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 200
    return res.get_json()


def test_resumen_sin_extractos(client, token):
    assert resumen(client, token) == {"has_data": False, "statements_count": 0}


def test_resumen_del_ultimo_periodo(client, token, ia_falsa):
    subir(client, token, pdf_minimo("EXTRACTO OCTUBRE"))
    datos = resumen(client, token)
    ultimo = datos["latest"]
    assert ultimo["income"] == 1270.00
    assert ultimo["expenses"] == 787.35
    assert ultimo["net"] == 482.65
    # La serie empieza en el saldo inicial (tras los movimientos del día 1) y acaba en el saldo final
    assert datos["balance_series"][0] == {"date": "2026-10-01", "balance": 2750.00}
    assert datos["balance_series"][-1]["balance"] == 1982.65
    assert [t["description"] for t in datos["top_expenses"]] == ["ALQUILER", "SUPERMERCADO", "RECIBO LUZ"]
    assert datos["recent"][0]["description"] == "RECIBO LUZ"


def test_resumen_mensual_y_ultimo_extracto_por_fecha_no_por_subida(client, token, ia_falsa):
    subir(client, token, pdf_minimo("EXTRACTO OCTUBRE"))
    ia_falsa.respuesta = json.dumps(EXTRACTO_SEPTIEMBRE)
    subir(client, token, pdf_minimo("EXTRACTO SEPTIEMBRE"))   # se sube después, pero es más antiguo
    datos = resumen(client, token)
    assert datos["latest"]["period_end"] == "2026-10-31"
    assert datos["monthly"] == [
        {"month": "2026-09", "income": 1250.00, "expenses": 1150.00, "net": 100.00},
        {"month": "2026-10", "income": 1270.00, "expenses": 787.35, "net": 482.65},
    ]


def test_resumen_no_cuenta_dos_veces_extractos_solapados(client, token, ia_falsa):
    subir(client, token, pdf_minimo("EXTRACTO OCTUBRE"))
    # Otro PDF del mismo banco que repite el periodo (p. ej. un extracto trimestral)
    subir(client, token, pdf_minimo("EXTRACTO TRIMESTRAL"))
    octubre = resumen(client, token)["monthly"][-1]
    assert octubre["income"] == 1270.00
    assert octubre["expenses"] == 787.35


def test_el_resumen_es_privado_de_cada_usuario(client, token, ia_falsa):
    subir(client, token, pdf_minimo("EXTRACTO OCTUBRE"))
    otro_token = crear_usuario_y_token(client, email="luis@example.com")
    assert resumen(client, otro_token)["has_data"] is False
