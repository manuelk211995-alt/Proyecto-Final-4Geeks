import { useEffect, useState, useMemo } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Sidebar } from "../components/Sidebar";
import { AssetCard } from "../components/AssetCard";
import { AIChat } from "../components/AIChat.jsx";
import "../styles/Dashboard.css";


const BASE = import.meta.env.VITE_BACKEND_URL;

const fmt = (n) =>
  new Intl.NumberFormat("es-ES", {
    style: "currency",
    currency: "EUR",
    maximumFractionDigits: 0,
  }).format(n);

const greeting = () => {
  const h = new Date().getHours();
  if (h < 12) return "Buenos días";
  if (h < 20) return "Buenas tardes";
  return "Buenas noches";
};

const today = () =>
  new Date().toLocaleDateString("es-ES", {
    weekday: "long",
    day: "numeric",
    month: "long",
    year: "numeric",
  });

const euros = (n) =>
  new Intl.NumberFormat("es-ES", { style: "currency", currency: "EUR" }).format(n ?? 0);

const fechaCorta = (iso) =>
  iso ? new Date(`${iso}T00:00:00`).toLocaleDateString("es-ES", { day: "numeric", month: "short" }) : "—";

const nombreMes = (yyyyMm) => {
  const [y, m] = yyyyMm.split("-").map(Number);
  return new Date(y, m - 1, 1).toLocaleDateString("es-ES", { month: "short", year: "2-digit" });
};

// Evolución real del saldo según el último extracto
function MiniChart({ series }) {
  const data = useMemo(() => series.map((p) => p.balance), [series]);

  const W = 560, H = 120, PAD = 8;
  const min  = Math.min(...data);
  const max  = Math.max(...data);
  const rng  = max - min || 1;
  const step = (W - PAD * 2) / (data.length - 1);

  const pts = data.map((v, i) => [
    PAD + i * step,
    H - PAD - ((v - min) / rng) * (H - PAD * 2),
  ]);

  const polyline = pts.map(([x, y]) => `${x},${y}`).join(" ");
  const area     = `${pts[0][0]},${H} ` + polyline + ` ${pts[pts.length - 1][0]},${H}`;

  const isUp = data[data.length - 1] >= data[0];

  return (
    <svg
      viewBox={`0 0 ${W} ${H}`}
      className="chart-svg"
      role="img"
      aria-label={`Saldo del ${fechaCorta(series[0].date)} al ${fechaCorta(series[series.length - 1].date)}: de ${euros(data[0])} a ${euros(data[data.length - 1])}`}
    >
      <defs>
        <linearGradient id="chartGrad" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%"   stopColor={isUp ? "#16a34a" : "#dc2626"} stopOpacity="0.12" />
          <stop offset="100%" stopColor={isUp ? "#16a34a" : "#dc2626"} stopOpacity="0" />
        </linearGradient>
      </defs>
      <polygon points={area} fill="url(#chartGrad)" />
      <polyline
        points={polyline}
        fill="none"
        stroke={isUp ? "#16a34a" : "#dc2626"}
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <circle
        cx={pts[pts.length - 1][0]}
        cy={pts[pts.length - 1][1]}
        r="3.5"
        fill={isUp ? "#16a34a" : "#dc2626"}
      />
    </svg>
  );
}

// Ingresos (verde) frente a gastos (rojo) de cada mes
function MonthlyBars({ monthly }) {
  const W = 560, H = 150, TOP = 8, BOTTOM = 22;
  const max   = Math.max(1, ...monthly.flatMap((m) => [m.income, m.expenses]));
  const slot  = W / monthly.length;
  const barW  = Math.min(28, slot * 0.32);
  const alto  = (v) => (v / max) * (H - TOP - BOTTOM);
  const base  = H - BOTTOM;

  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="bars-svg" role="img"
         aria-label="Ingresos y gastos por mes">
      <line x1="0" x2={W} y1={base} y2={base} stroke="#e5e7eb" />
      {monthly.map((m, i) => {
        const cx = slot * i + slot / 2;
        return (
          <g key={m.month}>
            <rect x={cx - barW - 2} y={base - alto(m.income)} width={barW} height={alto(m.income)}
                  rx="3" fill="#16a34a">
              <title>{`${nombreMes(m.month)} · ingresos ${euros(m.income)}`}</title>
            </rect>
            <rect x={cx + 2} y={base - alto(m.expenses)} width={barW} height={alto(m.expenses)}
                  rx="3" fill="#dc2626">
              <title>{`${nombreMes(m.month)} · gastos ${euros(m.expenses)}`}</title>
            </rect>
            <text x={cx} y={H - 6} textAnchor="middle" className="bars-label">{nombreMes(m.month)}</text>
          </g>
        );
      })}
    </svg>
  );
}

function MovementRow({ t }) {
  return (
    <div className="mov-row">
      <div className="mov-date">{fechaCorta(t.date)}</div>
      <div className="mov-desc" title={t.description}>{t.description}</div>
      <div className={`mov-amount ${t.amount < 0 ? "neg" : "pos"}`}>{euros(t.amount)}</div>
    </div>
  );
}

function AddFundsModal({ wallet, token, onClose, onSuccess }) {
  const [bankName, setBankName] = useState(wallet[0]?.bank_name ?? "");
  const [amount, setAmount] = useState("");
  const [mode, setMode] = useState(wallet.length > 0 ? "add" : "new");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  const selectedBank = wallet.find(b => b.bank_name === bankName);
  const current = Number(selectedBank?.liquidity ?? 0);

  const handleSubmit = async (e) => {
    e.preventDefault();

    if (!bankName || !amount) return;

    setSaving(true);
    setError("");

    const parsedAmount = parseFloat(amount);

    const method = mode === "new" ? "POST" : "PUT";
    const liquidity = mode === "add" ? current + parsedAmount : parsedAmount;

    try {
      const res = await fetch(`${BASE}/api/wallet`, {
        method,
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          bank_name: bankName,
          liquidity,
        }),
      });

      const data = await res.json();

      if (!res.ok) {
        setError(data.error || "Error al guardar.");
        return;
      }

      onSuccess(data.bank);
      onClose();
    } catch {
      setError("Error de conexión.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal-box" onClick={e => e.stopPropagation()}>
        <div className="modal-header">
          <h3>Banco y fondos</h3>
          <button className="modal-close" onClick={onClose}>x</button>
        </div>

        <form onSubmit={handleSubmit} className="modal-body">
          <div className="modal-field">
            <label className="modal-label">Operación</label>
            <div className="modal-toggle">
              <button
                type="button"
                className={`modal-toggle-btn${mode === "new" ? " active" : ""}`}
                onClick={() => {
                  setMode("new");
                  setBankName("");
                }}
              >
                Nuevo banco
              </button>

              {wallet.length > 0 && (
                <>
                  <button
                    type="button"
                    className={`modal-toggle-btn${mode === "add" ? " active" : ""}`}
                    onClick={() => {
                      setMode("add");
                      setBankName(wallet[0]?.bank_name ?? "");
                    }}
                  >
                    Añadir fondos
                  </button>

                  <button
                    type="button"
                    className={`modal-toggle-btn${mode === "set" ? " active" : ""}`}
                    onClick={() => {
                      setMode("set");
                      setBankName(wallet[0]?.bank_name ?? "");
                    }}
                  >
                    Cambiar saldo
                  </button>
                </>
              )}
            </div>
          </div>

          <div className="modal-field">
            <label className="modal-label">Banco</label>

            {mode === "new" ? (
              <input
                type="text"
                className="modal-input"
                placeholder="Santander"
                value={bankName}
                onChange={e => setBankName(e.target.value)}
                autoFocus
              />
            ) : (
              <select
                className="modal-select"
                value={bankName}
                onChange={e => setBankName(e.target.value)}
              >
                {wallet.map(b => (
                  <option key={b.id} value={b.bank_name}>
                    {b.bank_name}
                  </option>
                ))}
              </select>
            )}
          </div>

          <div className="modal-field">
            <label className="modal-label">
              {mode === "add" ? "Importe a añadir (€)" : "Saldo (€)"}
            </label>

            <input
              type="number"
              min="0"
              step="0.01"
              className="modal-input"
              placeholder="0.00"
              value={amount}
              onChange={e => setAmount(e.target.value)}
            />
          </div>

          {amount && bankName && (
            <div className="modal-preview">
              {mode === "new" ? (
                <>
                  Nuevo banco: <strong>{bankName}</strong> con <strong>{fmt(parseFloat(amount || 0))}</strong>
                </>
              ) : (
                <>
                  Saldo actual: <strong>{fmt(current)}</strong>
                  {" -> "}
                  <strong style={{ color: "#15803d" }}>
                    {mode === "add"
                      ? fmt(current + parseFloat(amount || 0))
                      : fmt(parseFloat(amount || 0))}
                  </strong>
                </>
              )}
            </div>
          )}

          {error && <div className="modal-error">{error}</div>}

          <button
            type="submit"
            className="modal-submit"
            disabled={saving || !amount || !bankName}
          >
            {saving ? "Guardando..." : "Guardar"}
          </button>
        </form>
      </div>
    </div>
  );
}

export function Dashboard() {
  const navigate = useNavigate();
  const token    = localStorage.getItem("token");

  const [profile,   setProfile]   = useState(null);
  const [favorites, setFavorites] = useState([]);
  const [wallet,    setWallet]    = useState([]);
  const [loading,   setLoading]   = useState(true);
  const [favMap,    setFavMap]    = useState({});
  const [showModal, setShowModal] = useState(false);
  const [summary,   setSummary]   = useState(null);   // resumen de los extractos bancarios

  const FEATURED = [
    { ticker: "AAPL",  name: "Apple",             type: "stock"  },
    { ticker: "VOO",   name: "Vanguard S&P 500",  type: "etf"    },
    { ticker: "VWIGX", name: "Vanguard Intl Growth", type: "fund" },
    { ticker: "BTC",   name: "Bitcoin",           type: "crypto" },
  ];

  useEffect(() => {
    if (!token) { navigate("/login"); return; }

    const headers = {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    };

    const fetchAll = async () => {
      try {
        const [profRes, favRes, walletRes, summaryRes] = await Promise.all([
          fetch(`${BASE}/api/profile`,  { headers }),
          fetch(`${BASE}/api/favorite`, { headers }),
          fetch(`${BASE}/api/wallet`,   { headers }),
          fetch(`${BASE}/api/statements/summary`, { headers }),
        ]);

        if (profRes.status === 401) { navigate("/login"); return; }

        const profData   = await profRes.json();
        const favData    = await favRes.json();
        const walletData = await walletRes.json();
        // Si el resumen falla, la cartera se sigue mostrando sin la parte de extractos
        setSummary(summaryRes.ok ? await summaryRes.json() : null);

        const favList       = Array.isArray(favData) ? favData : [];
        const favsByTicker  = {};
        favList.forEach(fav => {
          if (fav.asset_ticker) favsByTicker[fav.asset_ticker] = fav.id;
        });

        setProfile(profData);
        setFavorites(favList);
        setFavMap(favsByTicker);
        setWallet(Array.isArray(walletData) ? walletData : []);
      } catch (err) {
        console.error("Error cargando dashboard:", err);
      } finally {
        setLoading(false);
      }
    };

    fetchAll();
  }, [token, navigate]);

  const handleFavToggle = (newId, ticker) => {
    setFavMap(prev => {
      const next = { ...prev };
      if (newId) next[ticker] = newId;
      else delete next[ticker];
      return next;
    });
  };

  const handleFundsUpdate = (updatedBank) => {
  setWallet(prev => {
    const exists = prev.some(b => b.id === updatedBank.id);

    if (exists) {
      return prev.map(b => b.id === updatedBank.id ? updatedBank : b);
    }

    return [...prev, updatedBank];
  });
};

  const totalLiquidity = wallet.reduce(
    (sum, bank) => sum + Number(bank.liquidity ?? 0), 0
  );

  const latest    = summary?.has_data ? summary.latest : null;
  const series    = summary?.balance_series ?? [];
  const periodo   = latest ? `${fechaCorta(latest.period_start)} – ${fechaCorta(latest.period_end)}` : "";

  return (
    <div className="dash-wrap">
      <Sidebar
        email={profile?.email ?? ""}
        fullName={profile?.full_name ?? ""}
        avatarUrl={profile?.avatar_url ?? ""}
      />

      <div className="dash-main">
        <header className="topbar">
          <div className="topbar-title">
            <h2>{greeting()}, {profile?.full_name?.split(" ")[0] || profile?.email?.split("@")[0] || "Usuario"}</h2>
            <p>Resumen de tu cartera: {today()}</p>
          </div>
        </header>

        <main className="dash-content">
          {loading ? (
            <div className="dash-loading">
              <span className="spinner-border spinner-border-sm" role="status" />
              Cargando tu cartera…
            </div>
          ) : (
            <>
              <div className="section-title">Resumen</div>

              <div className="row g-3 mb-4">
                <div className="col-md-4">
                  <div className="stat-card dark">
                    <div className="stat-icon stat-icon-money">€</div>
                    <div className="stat-label">Liquidez total</div>
                    <div className="stat-value">{fmt(totalLiquidity)}</div>
                    <div className="stat-sub">
                      <span className="badge-up-dark">Multibank</span>
                    </div>
                  </div>
                </div>

                <div className="col-md-4">
                  <div className="stat-card">
                    <div className="stat-icon stat-icon-fav">★</div>
                    <div className="stat-label">Favoritos</div>
                    <div className="stat-value">{favorites.length}</div>
                    <div className="stat-sub">Activos seguidos</div>
                  </div>
                </div>

                <div className="col-md-4">
                  <div className="stat-card">
                    <div className="stat-icon stat-icon-bank">$</div>
                    <div className="stat-label">Bancos vinculados</div>
                    <div className="stat-value">{wallet.length}</div>
                    <div className="stat-sub">Saldo agregado activo</div>
                  </div>
                </div>
              </div>

              {latest && (
                <>
                  <div className="section-title">
                    Tus finanzas · {latest.bank_name || "Último extracto"} · {periodo}
                  </div>

                  <div className="row g-3 mb-4">
                    <div className="col-md-4">
                      <div className="stat-card">
                        <div className="stat-icon stat-icon-in">+</div>
                        <div className="stat-label">Ingresos</div>
                        <div className="stat-value fin-pos">{euros(latest.income)}</div>
                        <div className="stat-sub">Entradas del periodo</div>
                      </div>
                    </div>
                    <div className="col-md-4">
                      <div className="stat-card">
                        <div className="stat-icon stat-icon-out">−</div>
                        <div className="stat-label">Gastos</div>
                        <div className="stat-value fin-neg">{euros(latest.expenses)}</div>
                        <div className="stat-sub">Salidas del periodo</div>
                      </div>
                    </div>
                    <div className="col-md-4">
                      <div className="stat-card">
                        <div className="stat-icon stat-icon-net">=</div>
                        <div className="stat-label">Ahorro neto</div>
                        <div className={`stat-value ${latest.net < 0 ? "fin-neg" : "fin-pos"}`}>
                          {euros(latest.net)}
                        </div>
                        <div className="stat-sub">
                          {latest.income > 0
                            ? `${Math.round((latest.net / latest.income) * 100)}% de tus ingresos`
                            : "Ingresos − gastos"}
                          {latest.reconciliation_status === "no_cuadra" && (
                            <Link to="/statements" className="badge-warn">El extracto no cuadra: revísalo</Link>
                          )}
                        </div>
                      </div>
                    </div>
                  </div>
                </>
              )}

              <div className="row g-3 mb-4">
                <div className="col-md-8">
                  <div className="chart-card">
                    {series.length >= 2 ? (
                      <>
                        <div className="chart-card-header">
                          <div>
                            <div className="chart-title">Evolución de tu saldo</div>
                            <div className="chart-sub">
                              {latest.bank_name || "Último extracto"} · {periodo} · saldo al cierre de cada día
                            </div>
                          </div>
                          <div className="chart-total">{euros(series[series.length - 1].balance)}</div>
                        </div>
                        <MiniChart series={series} />
                        <div className="chart-axis">
                          <span>{fechaCorta(series[0].date)}</span>
                          <span>{fechaCorta(series[series.length - 1].date)}</span>
                        </div>
                      </>
                    ) : (
                      <div className="chart-empty">
                        <div className="chart-title">Evolución de tu saldo</div>
                        <p>
                          {latest
                            ? "Tu último extracto no muestra saldos, así que no podemos dibujar la evolución."
                            : "Sube el extracto de tu banco y verás aquí cómo evoluciona tu saldo día a día, junto a tus ingresos y gastos."}
                        </p>
                        <Link to="/statements" className="wallet-add-btn">Subir extracto</Link>
                      </div>
                    )}
                  </div>
                </div>

                <div className="col-md-4">
                  <div className="wallet-card">
                    <div className="wallet-card-header">
                      <div className="wallet-title">Mis bancos</div>
                      
                        <button
                          className="wallet-add-btn"
                          onClick={() => setShowModal(true)}
                        >
                          + Añadir fondos
                        </button>
                      
                    </div>
                    {wallet.length === 0 ? (
                      <p className="dash-empty">No tienes bancos vinculados aún.</p>
                    ) : (
                      <div className="wallet-list">
                        {wallet.map(bank => (
                          <div className="bank-row" key={bank.id}>
                            <div className="bank-icon">
                              {(bank.bank_name ?? "B").slice(0, 3).toUpperCase()}
                            </div>
                            <div className="bank-name">{bank.bank_name ?? "Banco"}</div>
                            <div className="bank-liquidity">{fmt(bank.liquidity)}</div>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                </div>
              </div>

              {latest && (
                <div className="row g-3 mb-4">
                  <div className="col-md-6">
                    <div className="chart-card">
                      <div className="chart-card-header">
                        <div>
                          <div className="chart-title">Ingresos vs gastos por mes</div>
                          <div className="chart-sub">Según tus extractos subidos</div>
                        </div>
                        <div className="bars-legend">
                          <span><i className="dot pos" />Ingresos</span>
                          <span><i className="dot neg" />Gastos</span>
                        </div>
                      </div>
                      <MonthlyBars monthly={summary.monthly} />
                    </div>
                  </div>

                  <div className="col-md-6">
                    <div className="chart-card">
                      <div className="chart-title">Mayores gastos</div>
                      <div className="chart-sub">{periodo}</div>
                      {summary.top_expenses.length === 0 ? (
                        <p className="dash-empty">No hay gastos en este periodo.</p>
                      ) : (
                        summary.top_expenses.map((t) => <MovementRow key={t.id} t={t} />)
                      )}
                    </div>
                  </div>

                  <div className="col-12">
                    <div className="chart-card">
                      <div className="chart-card-header">
                        <div>
                          <div className="chart-title">Últimos movimientos</div>
                          <div className="chart-sub">De todos tus extractos</div>
                        </div>
                        <Link to="/statements" className="wallet-add-btn">Ver extractos</Link>
                      </div>
                      {summary.recent.map((t) => <MovementRow key={t.id} t={t} />)}
                    </div>
                  </div>
                </div>
              )}

              <div className="section-title">Activos destacados</div>

              <div className="row g-3 mb-4">
                {FEATURED.map((asset, i) => (
                  <div className="col-md-3" key={asset.ticker}>
                    <AssetCard
                      ticker={asset.ticker}
                      name={asset.name}
                      type={asset.type}
                      favoriteId={favMap[asset.ticker] ?? null}
                      onFavToggle={handleFavToggle}
                      showSignal={true}
                      delay={i * 1200}
                    />
                  </div>
                ))}
              </div>
            </>
          )}
        </main>
      </div>

      <AIChat />

      {showModal && (
        <AddFundsModal
          wallet={wallet}
          token={token}
          onClose={() => setShowModal(false)}
          onSuccess={handleFundsUpdate}
        />
      )}
    </div>
  );
}