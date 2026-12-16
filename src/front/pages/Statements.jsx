import { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Sidebar } from "../components/Sidebar";
import "../styles/Statements.css";

const BASE = import.meta.env.VITE_BACKEND_URL;

const euros = (n) =>
  n === null || n === undefined
    ? "—"
    : new Intl.NumberFormat("es-ES", { style: "currency", currency: "EUR" }).format(n);

const fecha = (iso) =>
  iso ? new Date(`${iso}T00:00:00`).toLocaleDateString("es-ES") : "—";

const ESTADOS = {
  cuadra:     { texto: "Cuadra",            clase: "ok"   },
  no_cuadra:  { texto: "No cuadra",         clase: "fail" },
  sin_saldos: { texto: "Sin saldos que comprobar", clase: "warn" },
};

function EstadoConciliacion({ statement }) {
  const estado = ESTADOS[statement.reconciliation_status] ?? ESTADOS.sin_saldos;
  return (
    <div className={`st-reconcile ${estado.clase}`}>
      <strong>{estado.texto}</strong>
      {statement.reconciliation_status === "cuadra" && (
        <span>Saldo inicial + movimientos = saldo final.</span>
      )}
      {statement.reconciliation_status === "no_cuadra" && (
        <span>
          Diferencia de {euros(statement.difference)}: puede faltar un movimiento o haber un
          importe mal leído. Revisa el extracto antes de fiarte de estos datos.
        </span>
      )}
      {statement.reconciliation_status === "sin_saldos" && (
        <span>El extracto no muestra saldo inicial y final, así que no se ha podido comprobar.</span>
      )}
    </div>
  );
}

export function Statements() {
  const navigate = useNavigate();
  const token    = localStorage.getItem("token");
  const inputRef = useRef(null);

  const [profile,    setProfile]    = useState(null);
  const [statements, setStatements] = useState([]);
  const [selectedId, setSelectedId] = useState(null);
  const [loading,    setLoading]    = useState(true);
  const [uploading,  setUploading]  = useState(false);
  const [file,       setFile]       = useState(null);
  const [error,      setError]      = useState("");
  const [notice,     setNotice]     = useState("");

  const authHeader = { Authorization: `Bearer ${token}` };

  useEffect(() => {
    if (!token) { navigate("/login"); return; }

    const fetchData = async () => {
      try {
        const [profRes, stRes] = await Promise.all([
          fetch(`${BASE}/api/profile`,    { headers: authHeader }),
          fetch(`${BASE}/api/statements`, { headers: authHeader }),
        ]);
        if (profRes.status === 401) { navigate("/login"); return; }
        const [profData, stData] = await Promise.all([profRes.json(), stRes.json()]);
        setProfile(profData);
        const list = Array.isArray(stData) ? stData : [];
        setStatements(list);
        if (list.length) setSelectedId(list[0].id);
      } catch (err) {
        console.error(err);
        setError("No se pudieron cargar tus extractos.");
      } finally {
        setLoading(false);
      }
    };

    fetchData();
  }, []);

  const handleUpload = async (e) => {
    e.preventDefault();
    setError("");
    setNotice("");
    if (!file) { setError("Elige primero un extracto en PDF."); return; }

    const form = new FormData();
    form.append("file", file);

    setUploading(true);
    try {
      const res  = await fetch(`${BASE}/api/statements`, {
        method: "POST",
        headers: authHeader,   // sin Content-Type: el navegador pone el boundary del multipart
        body: form,
      });
      const data = await res.json();
      if (!res.ok) { setError(data.error || "No se pudo procesar el extracto."); return; }

      const st = data.statement;
      setStatements((prev) => [st, ...prev.filter((s) => s.id !== st.id)]);
      setSelectedId(st.id);
      const cartera = data.wallet
        ? ` Saldo de ${data.wallet.bank_name} ${data.wallet.created ? "añadido a" : "actualizado en"} tu cartera: ${euros(data.wallet.liquidity)}.`
        : "";
      setNotice(
        <>
          {data.cached
            ? "Este extracto ya estaba procesado: se muestra el resultado guardado."
            : `Extracto procesado.${cartera}`}{" "}
          <Link to="/dashboard">Ver mis ingresos y gastos en Mi cartera →</Link>
        </>
      );
      setFile(null);
      if (inputRef.current) inputRef.current.value = "";
    } catch (err) {
      console.error(err);
      setError("Error de conexión con el servidor.");
    } finally {
      setUploading(false);
    }
  };

  const handleDelete = async (id) => {
    if (!window.confirm("¿Eliminar este extracto y sus movimientos?")) return;
    try {
      const res = await fetch(`${BASE}/api/statements/${id}`, { method: "DELETE", headers: authHeader });
      if (!res.ok) { setError("No se pudo eliminar el extracto."); return; }
      const rest = statements.filter((s) => s.id !== id);
      setStatements(rest);
      setSelectedId(rest[0]?.id ?? null);
    } catch (err) {
      console.error(err);
      setError("Error de conexión con el servidor.");
    }
  };

  const selected  = statements.find((s) => s.id === selectedId) ?? null;
  const movs      = selected?.transactions ?? [];
  const ingresos  = movs.filter((t) => t.amount >= 0).reduce((acc, t) => acc + t.amount, 0);
  const gastos    = movs.filter((t) => t.amount < 0).reduce((acc, t) => acc + t.amount, 0);

  return (
    <div className="statements-page">
      <Sidebar
        email={profile?.email ?? ""}
        fullName={profile?.full_name ?? ""}
        avatarUrl={profile?.avatar_url ?? ""}
      />

      <div className="statements-main">
        <header className="statements-topbar">
          <div>
            <h2>Extractos bancarios</h2>
            <p>Sube el PDF de tu banco y la IA extrae tus ingresos y gastos</p>
          </div>
        </header>

        <main className="statements-content">
          <form className="st-upload" onSubmit={handleUpload}>
            <input
              ref={inputRef}
              type="file"
              accept="application/pdf,.pdf"
              onChange={(e) => setFile(e.target.files?.[0] ?? null)}
              disabled={uploading}
            />
            <button type="submit" className="st-btn" disabled={uploading || !file}>
              {uploading ? (
                <>
                  <span className="spinner-border spinner-border-sm me-2" role="status" />
                  Leyendo extracto…
                </>
              ) : "Procesar extracto"}
            </button>
            <small aria-live="polite">
              {uploading
                ? "La IA está leyendo tus movimientos. Puede tardar hasta un minuto, no cierres la página."
                : "PDF de hasta 5 MB. El archivo no se guarda: solo los movimientos extraídos."}
            </small>
          </form>

          {error  && <div className="st-alert error">{error}</div>}
          {notice && <div className="st-alert info">{notice}</div>}

          {loading ? (
            <div className="st-empty">
              <span className="spinner-border spinner-border-sm" role="status" /> Cargando extractos…
            </div>
          ) : statements.length === 0 ? (
            <div className="st-empty">
              <h3>Aún no has subido ningún extracto</h3>
              <p>Sube el extracto mensual de tu banco para ver tus movimientos en un solo lugar.</p>
            </div>
          ) : (
            <div className="st-layout">
              <aside className="st-list">
                {statements.map((s) => (
                  <button
                    key={s.id}
                    className={`st-list-item${s.id === selectedId ? " active" : ""}`}
                    onClick={() => setSelectedId(s.id)}
                  >
                    <span className="st-list-bank">{s.bank_name || s.file_name || "Extracto"}</span>
                    <span className="st-list-period">{fecha(s.period_start)} – {fecha(s.period_end)}</span>
                    <span className={`st-dot ${ESTADOS[s.reconciliation_status]?.clase ?? "warn"}`} />
                  </button>
                ))}
              </aside>

              {selected && (
                <section className="st-detail">
                  <div className="st-detail-head">
                    <div>
                      <h3>{selected.bank_name || "Extracto"}</h3>
                      <p>{selected.file_name} · {fecha(selected.period_start)} – {fecha(selected.period_end)}</p>
                    </div>
                    <button className="st-btn-ghost" onClick={() => handleDelete(selected.id)}>
                      Eliminar
                    </button>
                  </div>

                  <EstadoConciliacion statement={selected} />

                  <div className="st-kpis">
                    <div><span>Saldo inicial</span><strong>{euros(selected.opening_balance)}</strong></div>
                    <div><span>Ingresos</span><strong className="pos">{euros(ingresos)}</strong></div>
                    <div><span>Gastos</span><strong className="neg">{euros(gastos)}</strong></div>
                    <div><span>Saldo final</span><strong>{euros(selected.closing_balance)}</strong></div>
                  </div>

                  <table className="st-table">
                    <thead>
                      <tr><th>Fecha</th><th>Concepto</th><th className="num">Importe</th></tr>
                    </thead>
                    <tbody>
                      {movs.map((t) => (
                        <tr key={t.id}>
                          <td>{fecha(t.date)}</td>
                          <td>{t.description}</td>
                          <td className={`num ${t.amount < 0 ? "neg" : "pos"}`}>{euros(t.amount)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </section>
              )}
            </div>
          )}
        </main>
      </div>
    </div>
  );
}
