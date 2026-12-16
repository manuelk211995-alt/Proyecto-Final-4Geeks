# Design del Frontend — Economos

## 1. Descripción General

Economos es una aplicación web de gestión de carteras de inversión que permite a los usuarios consultar mercados financieros en tiempo real, gestionar liquidez bancaria, guardar favoritos, leer noticias y chatear con un asesor IA (EconomIA). Construida sobre el boilerplate de 4Geeks Academy (React + Flask).

## 2. Stack Tecnológico

| Tecnología | Versión | Propósito |
|---|---|---|
| React | ^18.2.0 | UI library |
| React Router DOM | ^6.18.0 | Enrutamiento SPA |
| Vite | ^4.4.8 | Bundler / dev server |
| CSS vanilla | — | Estilos por componente |
| Bootstrap 5.3.2 | CDN | Layout grid (clases `.row`, `.col-md-*`) |
| Font Awesome 6.5.2 | CDN | Iconos del Landing (no usados en app) |
| Google Fonts | CDN | DM Sans, DM Mono, Inter |

## 3. Estructura de Archivos

```
src/front/
├── assets/img/              # Imágenes estáticas
├── components/              # Componentes reutilizables
│   ├── AIChat.jsx
│   ├── AssetCard.jsx
│   ├── BackendURL.jsx
│   ├── Footer.jsx
│   ├── Navbar.jsx
│   ├── ScrollToTop.jsx
│   └── Sidebar.jsx
├── hooks/
│   └── useGlobalReducer.jsx  # Context + useReducer global
├── pages/                    # Páginas / vistas
│   ├── Landing.jsx
│   ├── Login.jsx
│   ├── Register.jsx
│   ├── Dashboard.jsx
│   ├── Markets.jsx
│   ├── Favorites.jsx
│   ├── News.jsx
│   ├── Profile.jsx
│   ├── Home.jsx              # (demo boilerplate)
│   ├── Demo.jsx              # (demo boilerplate)
│   ├── Single.jsx            # (demo boilerplate)
│   └── Layout.jsx            # (sin usar en rutas)
├── styles/                   # CSS por página/componente
│   ├── Landing.css
│   ├── Login.css
│   ├── Register.css
│   ├── Dashboard.css
│   ├── Sidebar.css
│   ├── AssetCard.css
│   ├── Markets.css
│   ├── Favorites.css
│   ├── News.css
│   ├── Profile.css
│   └── AIChat.css
├── routes.jsx                # Configuración de rutas
├── store.js                  # Estado global inicial + reducer
├── main.jsx                  # Entry point
└── index.css                 # Global styles (vacío)
```

## 4. Árbol de Componentes

```
<Main> (main.jsx)
├── <StoreProvider> (Context + useReducer)
│   └── <RouterProvider router={router}>
│       ├── [Públicas]
│       │   ├── <Landing />                  → ruta: /
│       │   ├── <Login />                    → ruta: /login
│       │   └── <Register />                 → ruta: /register
│       ├── [Protegidas - incluyen Sidebar + AIChat]
│       │   ├── <Dashboard />                → ruta: /dashboard
│       │   │   ├── <Sidebar />
│       │   │   ├── <MiniChart />           (inline)
│       │   │   ├── <AddFundsModal />       (inline)
│       │   │   ├── <AssetCard /> × 4
│       │   │   └── <AIChat />
│       │   ├── <Markets />                  → ruta: /markets
│       │   │   ├── <Sidebar />
│       │   │   ├── <AssetCard /> × N
│       │   │   └── <AIChat />
│       │   ├── <Favorites />                → ruta: /favorites
│       │   │   ├── <Sidebar />
│       │   │   ├── <AssetCard /> × N
│       │   │   └── <AIChat />
│       │   ├── <News />                     → ruta: /news
│       │   │   ├── <Sidebar />
│       │   │   └── <AIChat />
│       │   └── <Profile />                  → ruta: /profile
│       │       ├── <Sidebar />
│       │       └── <AIChat />
│       └── [Demo]
│           ├── <Demo />                     → ruta: /demo
│           └── <Single />                   → ruta: /single/:theId
```

## 5. Enrutamiento

Definido en `src/front/routes.jsx` usando `createBrowserRouter` + `createRoutesFromElements`.

| Ruta | Componente | Layout | Auth | Descripción |
|---|---|---|---|---|
| `/` | `<Landing />` | No | No | Landing pública con hero, features, stats, CTA |
| `/login` | `<Login />` | No | No | Formulario de inicio de sesión con validación |
| `/register` | `<Register />` | No | No | Formulario de registro con indicador de fortaleza |
| `/dashboard` | `<Dashboard />` | No | Sí | Panel principal: liquidez, mini chart, bancos, destacados |
| `/markets` | `<Markets />` | No | Sí | Explorador de 80+ activos con filtros por tipo/señal |
| `/favorites` | `<Favorites />` | No | Sí | Activos guardados como favoritos, agrupados por tipo |
| `/news` | `<News />` | No | Sí | Feed de noticias financieras paginado |
| `/profile` | `<Profile />` | No | Sí | Gestión de perfil (nombre, empresa, avatar URL) |
| `/demo` | `<Demo />` | No | No | Página demo del boilerplate |
| `/single/:theId` | `<Single />` | No | No | Detalle de todo demo |

**Control de auth:** Cada página protegida verifica `localStorage.getItem("token")` en un `useEffect` y redirige a `/login` con `useNavigate()` si no existe.

## 6. Gestión de Estado

### 6.1 Estado Global (Context + useReducer)

- **Archivo:** `src/front/store.js` + `src/front/hooks/useGlobalReducer.jsx`
- **Provider:** `<StoreProvider>` envuelve toda la app en `main.jsx`
- **Estado:** Solo contiene `{ message, todos }` — usado exclusivamente por las páginas demo (Home, Demo, Single)
- **Hook:** `useGlobalReducer()` devuelve `{ store, dispatch }`

### 6.2 Estado Local (useState en cada página)

| Página | Estados locales |
|---|---|
| Dashboard | `profile, favorites, wallet, loading, favMap, showModal` |
| Markets | `profile, favMap, signals, typeFilter, sigFilter` |
| Favorites | `profile, favorites, favMap, signals, typeFilter, sigFilter` |
| News | `articles, page, totalPages, loading` |
| Profile | `profile, saving, error` |
| Login / Register | `email, password, error, loading` |

**No hay estado compartido entre páginas** (cada página hace sus propios fetch al backend).

## 7. Data Flow (API Calls)

### 7.1 Autenticación
```
POST /api/signup  → { email, password }          → JWT no devuelto, redirige a login
POST /api/login   → { email, password }          → { token } → guardado en localStorage("token")
```

### 7.2 Perfil
```
GET  /api/profile   → Authorization: Bearer {token}  → { email, full_name, company, avatar_url }
PUT  /api/profile   → { full_name, company, avatar_url }
```

### 7.3 Wallet / Bancos
```
GET  /api/wallet      → [{ id, bank_name, liquidity }]
POST /api/wallet      → { bank_name, liquidity }
PUT  /api/wallet      → { bank_name, liquidity }   (actualiza por nombre)
DELETE /api/wallet/:id
```

### 7.4 Favoritos
```
GET  /api/favorite              → [{ id, asset_ticker, asset_name, asset_type }]
POST /api/favorite/:type/:ticker  → { favorite: { id, ... } }
DELETE /api/favorite/:id
```

### 7.5 Datos de Mercado (Yahoo Finance)
```
GET /api/stocks/yf_recommendation?ticker=AAPL  → { price, change_percent_30d, signal, sector, market_cap, week_52_high, week_52_low }
GET /api/funds/yf_recommendation?ticker=VOO     → (misma estructura)
GET /api/crypto/yf_recommendation?ticker=BTC    → (misma estructura, appends -USD)
```

**Cache:** Los resultados se cachean en `localStorage` con TTL de 6 horas (`CACHE_TTL = 6 * 60 * 60 * 1000`).

### 7.6 Noticias
```
GET /api/news?page=1  → { articles: [...], total_pages: N }
```

### 7.7 Asesor IA
```
POST /api/ask-ai  → { question, ticker? }  → { reply: "..." }
```

## 8. Señales de Trading (Lógica del Backend)

Cada activo recibe una señal basada en:
- **COMPRAR:** `change_pct > 5` AND precio > media 30d AND media 7d > media 30d
- **VENDER:** `change_pct < -5` AND precio < media 30d AND media 7d < media 30d
- **MANTENER:** `|change_pct| <= 3` (o cualquier otro caso)

Colores en UI: COMPRAR = verde, VENDER = rojo, MANTENER = gris.

## 9. Sistema de Diseño

### 9.1 Tipografía

| Fuente | Uso | Carga |
|---|---|---|
| **DM Sans** (300–700) | Body, títulos, navegación | Google Fonts |
| **DM Mono** (400–500) | Precios, números, valores monetarios | Google Fonts |
| **Inter** | Login / Register | Google Fonts (en Login.css, Register.css) |

### 9.2 Paleta de Colores

| Variable / Uso | Color | Hex |
|---|---|---|
| Sidebar bg | Negro suave | `#1e2025` |
| Sidebar hover | Gris oscuro | `#24282e` / `#2e333a` |
| Sidebar text | Gris claro | `#8a8f98` |
| Content bg | Gris muy claro | `#f3f4f6` |
| Card bg | Blanco | `#ffffff` |
| Texto principal | Casi negro | `#1e2025` |
| Texto secundario | Gris medio | `#6b7280` |
| Texto muted | Gris claro | `#9ca3af` |
| Bordes | Gris suave | `#e2e5ea` |
| **Verde (buy)** | Verde | `#16a34a` |
| **Rojo (sell)** | Rojo | `#dc2626` |
| **Azul (stock)** | Azul | `#3b82f6` |
| **Púrpura (crypto)** | Púrpura | `#a855f7` |
| **Amarillo (signal)** | Amarillo | `#ca8a04` |

### 9.3 Layout

- **Sidebar:** Fixed left, 220px width, 100vh, oscuro
- **Main content:** `margin-left: 220px`, padding ~24px
- **Topbar:** Header dentro del main con saludo y fecha
- **Grids:** CSS Grid (`grid-template-columns: repeat(4, 1fr)` para Markets, `repeat(3, 1fr)` para News, `repeat(2, 1fr)` para Profile)
- **Responsive:** Uso parcial de clases Bootstrap (`.row`, `.col-md-*`, `.g-3`). Sidebar no tiene versión responsive/hamburguesa.

### 9.4 Componentes UI Comunes

| Componente | Descripción |
|---|---|
| **Sidebar** | Navegación fija con iconos SVG inline, badge "Live" en Mercados, info de usuario abajo, botón de cerrar sesión |
| **Topbar** | Header interno con título y subtítulo, sin navegación |
| **AssetCard** | Card de activo con icono, ticker, nombre, tipo, precio, cambio %, sector, 52w range, market cap, señal, botón de favorito estrella |
| **StatCard** | Card de estadística con icono, label, valor grande, badge/subtexto |
| **FilterBar** | Botones de filtro por tipo (Todos/Stocks/ETFs/Fondos/Crypto) y por señal (Todas/Comprar/Mantener/Vender) |
| **Modal (AddFunds)** | Modal de gestión de bancos con toggle entre Nuevo banco/Añadir fondos/Cambiar saldo |
| **AIChat** | Panel flotante (botón + drawer) con select de activo y campo de pregunta para el asesor IA |
| **SignalBadge** | Badge de señal de trading (COMPRAR↑ verde / VENDER↓ rojo / MANTENER→ gris) |

### 9.5 Estados de Componentes

Cada componente maneja:
- **Loading:** Spinner `spinner-border` de Bootstrap + texto "Cargando…"
- **Empty:** Mensaje descriptivo (ej. "No tienes bancos vinculados aún.", "No hay activos que coincidan")
- **Error:** Mensaje de error en rojo (ej. "Sin datos", "Error al cargar datos")
- **Success:** Datos renderizados normalmente
- **Saving:** Botón deshabilitado con texto "Guardando…"

## 10. Lista Hardcodeada de Activos

El frontend contiene 80+ activos hardcodeados en `Markets.jsx` y `AIChat.jsx` (duplicados). No se obtienen del backend.

| Tipo | Cantidad | Ejemplos |
|---|---|---|
| stock | 20 | AAPL, MSFT, NVDA, TSLA, GOOGL, AMZN, META… |
| etf | 20 | SPY, VOO, QQQ, ARKK, GLD, BND… |
| fund | 20 | FXAIX, VTSAX, VFIAX, DODGX, PRGFX… |
| crypto | 20 (Markets) / 19 (AIChat) | BTC, ETH, SOL, XRP, ADA, DOT… |

## 11. Variables de Entorno

| Variable | Uso |
|---|---|
| `VITE_BACKEND_URL` | Base URL de la API Flask (ej. `http://localhost:3001`) |
| `VITE_BASENAME` | Base path para el router (default: `/`) |

## 12. Scripts de Desarrollo

```bash
npm run dev      # Inicia Vite dev server (puerto 3000)
npm run build    # Compila a dist/
npm run preview  # Previsualiza build
npm run lint     # ESLint sobre archivos .js y .jsx
```

## 13. Convenciones de Código

- **Nombres de archivos:** PascalCase para componentes (`AssetCard.jsx`), camelCase para hooks (`useGlobalReducer.jsx`)
- **Exportaciones:** Named exports (`export function ComponentName`)
- **Estilos:** CSS puro, un archivo por página/componente, importado directamente
- **API calls:** `fetch` nativo, sin librería de cliente HTTP
- **Idioma:** Español (UI, señales, traducciones, nombres)

## 14. Deuda Técnica / Mejoras Pendientes

- No hay layout wrapper en rutas — Sidebar y AIChat se incluyen manualmente en cada página
- Autenticación sin contexto compartido (cada página lee `localStorage` por separado)
- API calls duplicadas y sin centralizar
- Sin tipo de datos (TypeScript no integrado)
- El store global solo sirve para las páginas demo
- Lista de activos hardcodeada en dos archivos
- Sidebar no responsive
- Sin tests automatizados
