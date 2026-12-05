import { HubCompanies } from "./features/settings/HubCompanies";
import { useEffect, useState } from "react";
import {
  Building2,
  MessagesSquare,
  Database,
  ArrowRight,
  LogOut,
  RefreshCw,
  ShieldCheck,
} from "lucide-react";
import {
  api,
  message,
  type Company,
  type Page,
  type SourceStatus,
  type User,
  type LoginResult,
} from "./services/api";
import { Collection } from "./features/analyses/Collection";
import { ImportIntegrator } from "./features/settings/ImportIntegrator";
import { Companies } from "./features/settings/Companies";

export function App() {
  const [token, setToken] = useState(
    () => localStorage.getItem("analise_ia_token") ?? "",
  );
  const [user, setUser] = useState<User | null>(null);
  const [authContext, setAuthContext] = useState<{
    mode: "external" | "standalone";
    setup_required: boolean;
    integrator_configured?: boolean;
    default_origin?: "local" | "integrador";
  }>({ mode: "external", setup_required: false });
  const [loginOrigin, setLoginOrigin] = useState<"local" | "integrador">(
    "local",
  );
  useEffect(() => {
    let current = true;
    api<{
      mode: "external" | "standalone";
      setup_required: boolean;
      integrator_configured?: boolean;
      default_origin?: "local" | "integrador";
    }>("/auth/context", "")
      .then((value) => {
        if (current) {
          setAuthContext(value);
          setLoginOrigin(value.default_origin ?? "local");
        }
      })
      .catch(() => {
        if (current)
          setLoginError(
            "Não foi possível verificar o modo da aplicação. Confira o servidor e atualize a página.",
          );
      });
    return () => {
      current = false;
    };
  }, []);
  const standalone = (user?.origem ?? loginOrigin) === "local";
  const [password, setPassword] = useState("");
  const [entry, setEntry] = useState("");
  const [loginBusy, setLoginBusy] = useState(false);
  const [loginError, setLoginError] = useState("");
  const [tab, setTab] = useState<
    "companies" | "source" | "integrator" | "collection"
  >("collection");
  const [companies, setCompanies] = useState<Company[]>([]);
  const [companyId, setCompanyId] = useState("");
  const [companyRevision, setCompanyRevision] = useState(0);
  const [companyError, setCompanyError] = useState("");
  const isAdmin = user?.perfil === "admin";
  const selectedCompany = companies.find(
    (item) => String(item.id) === companyId,
  );
  useEffect(() => {
    if (!token || !user) return;
    const controller = new AbortController();
    async function loadCompanies() {
      const items: Company[] = [];
      let page = 1;
      while (!controller.signal.aborted) {
        const result = await api<Page<Company>>(
          `/companies?page=${page}&size=100`,
          token,
          { signal: controller.signal },
        );
        items.push(...result.items);
        if (!isAdmin || !result.has_next || !result.items.length) break;
        page++;
      }
      if (controller.signal.aborted) return;
      setCompanies(items);
      setCompanyId((id) =>
        items.some((item) => String(item.id) === id)
          ? id
          : String(items[0]?.id ?? ""),
      );
      setCompanyError("");
    }
    loadCompanies().catch((cause) => {
      if (!controller.signal.aborted) setCompanyError(message(cause));
    });
    return () => controller.abort();
  }, [token, user, isAdmin, companyRevision]);
  const [source, setSource] = useState<SourceStatus | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [refresh, setRefresh] = useState(0);
  useEffect(() => {
    if (!token || !isAdmin || tab !== "source") return;
    let current = true;
    setLoading(true);
    setError("");
    const task = api<SourceStatus>("/source", token).then((value) => {
      if (current) setSource(value);
    });
    task
      .catch((e) => {
        if (current) setError(message(e));
      })
      .finally(() => {
        if (current) setLoading(false);
      });
    return () => {
      current = false;
    };
  }, [token, refresh, isAdmin, tab]);
  function clearSession() {
    localStorage.removeItem("analise_ia_token");
    setToken("");
    setUser(null);
    setCompanies([]);
    setCompanyId("");
    setCompanyError("");
    setSource(null);
    setError("");
  }
  useEffect(() => {
    const expired = () => {
      clearSession();
      setLoginError("Sessão expirada. Entre novamente com usuário e senha.");
    };
    window.addEventListener("auth-expired", expired);
    return () => window.removeEventListener("auth-expired", expired);
  }, []);
  useEffect(() => {
    if (!token) return;
    let current = true;
    api<User>("/auth/me", token)
      .then((value) => {
        if (current) {
          setUser(value);
        }
      })
      .catch((e) => {
        if (current) {
          clearSession();
          setLoginError(message(e));
        }
      });
    return () => {
      current = false;
    };
  }, [token]);
  async function logout() {
    try {
      await api("/auth/logout", token, { method: "POST" });
      clearSession();
    } catch (e) {
      setError(message(e));
    }
  }
  async function login(event: React.FormEvent) {
    event.preventDefault();
    setLoginBusy(true);
    setLoginError("");
    try {
      const result = await api<LoginResult>("/auth/login", "", {
        method: "POST",
        body: JSON.stringify({
          usuario: entry.trim(),
          senha: password,
          origem: loginOrigin,
        }),
      });
      localStorage.setItem("analise_ia_token", result.token);
      setToken(result.token);
      setUser(result.usuario);
      setTab("collection");
      setEntry("");
      setPassword("");
    } catch (e) {
      setLoginError(message(e));
    } finally {
      setLoginBusy(false);
    }
  }
  if (token && !user)
    return (
      <main className="login-page">
        <p role="status">Validando sessão…</p>
      </main>
    );
  if (!token)
    return (
      <main className="login-page">
        <div className="login-intro">
          <div className="brand">
            <img className="brand-symbol" src="/logo-intermedius.png" alt="" />
            Análise IA <span className="brand-divider">/</span> FLW
          </div>
          <h1>
            As integrações certas.
            <br />
            Tudo em um lugar.
          </h1>
          <p>
            Configure seus provedores de inteligência artificial e consulte as
            empresas configuradas.
          </p>
          <div className="login-trust">
            <ShieldCheck size={20} />
            <span>
              Credenciais protegidas.
              <br />
              {standalone
                ? "Banco próprio, sem dependência do integrador."
                : "Banco de origem em modo de leitura."}
            </span>
          </div>
        </div>
        <form className="login-form" onSubmit={login}>
          <h2>Acessar configurações</h2>
          <p>
            {standalone
              ? "Entre com o usuário e senha cadastrados nesta aplicação."
              : "Entre com o mesmo usuário e senha cadastrados no Hub Integrador."}
          </p>
          {authContext.integrator_configured && (
            <label>
              Origem do acesso
              <select
                value={loginOrigin}
                onChange={(e) =>
                  setLoginOrigin(e.target.value as "local" | "integrador")
                }
              >
                <option value="local">Usuário local · PostgreSQL</option>
                <option value="integrador">
                  Usuário do integrador · SQLite
                </option>
              </select>
            </label>
          )}
          {authContext.setup_required && loginOrigin === "local" && (
            <div className="feedback" role="status">
              <p>
                Banco próprio criado. Configure o primeiro administrador pelo
                configurador local:
              </p>
              <code>.venv/bin/python scripts/configurar.py --independente</code>
            </div>
          )}
          <label>
            Usuário
            <input
              autoFocus
              required
              type="text"
              autoComplete="username"
              maxLength={100}
              value={entry}
              onChange={(e) => setEntry(e.target.value)}
            />
          </label>
          <label>
            Senha
            <input
              required
              type="password"
              autoComplete="current-password"
              maxLength={1024}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </label>
          {loginError && (
            <p className="feedback error" role="alert">
              {loginError}
            </p>
          )}
          <button
            disabled={
              loginBusy ||
              (authContext.setup_required && loginOrigin === "local")
            }
            type="submit"
          >
            {loginBusy ? "Verificando…" : "Entrar no painel"}
            <ArrowRight size={17} />
          </button>
          <small>
            A sessão dura até 12 horas.{" "}
            {standalone
              ? "Acesso pelo administrador local."
              : "Seus usuários são gerenciados no Hub Integrador."}
          </small>
        </form>
      </main>
    );
  const nav = [
    {
      id: "collection" as const,
      label: "Coleta de conversas",
      Icon: MessagesSquare,
    },
    { id: "companies" as const, label: "Empresas", Icon: Building2 },
    { id: "source" as const, label: "Integrador", Icon: Database },
  ];
  return (
    <div className="app">
      <aside className="sidebar">
        <div className="brand">
          <img className="brand-symbol" src="/logo-intermedius.png" alt="" />
          <span>
            Análise IA<small>FLW · Intermedius</small>
          </span>
        </div>
        <nav aria-label="Navegação principal">
          {nav
            .filter(
              (item) =>
                user?.perfil === "admin" ||
                item.id === "companies" ||
                item.id === "collection",
            )
            .map(({ id, label, Icon }) => (
              <button
                key={id}
                className={tab === id ? "active" : ""}
                aria-current={tab === id ? "page" : undefined}
                onClick={() => {
                  setTab(id);
                }}
              >
                <Icon size={19} />
                {label}
              </button>
            ))}
        </nav>
        <div className="sidebar-bottom">
          <span className="local-dot" />
          Ambiente local
          <button className="text-button" onClick={logout}>
            <LogOut size={16} />
            Sair do painel
          </button>
        </div>
      </aside>
      <div className="workspace">
        <header className="topbar">
          {tab !== "collection" && <span>Configurações</span>}
          <div className="topbar-actions">
            <label className="topbar-company">
              <span className="sr-only">Empresa</span>
              <select
                value={companyId}
                disabled={!isAdmin || !companies.length}
                onChange={(event) => setCompanyId(event.target.value)}
              >
                {!companies.length && (
                  <option value="">Nenhuma empresa disponível</option>
                )}
                {companies.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.nome}
                  </option>
                ))}
              </select>
            </label>
            <span className="topbar-note">
              <ShieldCheck size={16} />
              {user?.nome} · {user?.perfil}
            </span>
            <button className="text-button mobile-logout" onClick={logout}>
              <LogOut size={16} />
              Sair
            </button>
          </div>
        </header>
        <main
          className="content content-wide"
          id="main-content"
        >
          {companyError && (
            <p className="feedback error" role="alert">
              {companyError}
            </p>
          )}
          {tab === "collection" && (
            <Collection
              key={companyId}
              token={token}
              selectedCompany={selectedCompany}
              canProcess={isAdmin}
            />
          )}
          {tab === "companies" && (
            <Companies
              token={token}
              standalone={true}
              onCompaniesChanged={() =>
                setCompanyRevision((value) => value + 1)
              }
              canCreate={user?.perfil === "admin" && user?.origem === "local"}
            />
          )}
          {tab === "integrator" && (
            <Companies token={token} apiBase="/integrator/companies" />
          )}
          {tab === "source" && (
            <>
              {!source?.hub_configured && <div className="section-title">
                <h1>Integrador</h1>
                <button
                  className="secondary"
                  disabled={loading}
                  onClick={() => setRefresh((v) => v + 1)}
                >
                  <RefreshCw size={16} />
                  Verificar conexão
                </button>
              </div>}
              {loading ? (
                <p role="status">Verificando banco…</p>
              ) : error ? (
                <p className="feedback error" role="alert">
                  {error}
                </p>
              ) : (
                source?.hub_configured ? (
                  <HubCompanies token={token} canRegister={user?.origem === "local"}
                    onRegistered={() => setCompanyRevision((value) => value + 1)} />
                ) : source && (
                  <section className="source-section">
                    <div className="source-title">
                      <Database size={26} />
                      <h2>PostgreSQL da aplicação</h2>
                      <span
                        className={`status ${source.connected ? "good" : "warning"}`}
                      >
                        {source.connected ? "Conectado" : "Conexão pendente"}
                      </span>
                    </div>
                    <p role="status">{source.message}</p>
                    <label>
                      Arquivo configurado
                      <output className="path">{source.path}</output>
                    </label>
                    <p className="footnote">
                      O PostgreSQL guarda usuários, sessões, cadastros,
                      configurações de IA e análises. O sistema funciona sem o
                      integrador.
                    </p>
                    <div className="detail-section">
                      <h3>SQLite do integrador · opcional</h3>
                      <p>
                        {source.integrator_configured
                          ? (source.integrator_message ??
                            "Conexão configurada.")
                          : "Nenhum SQLite externo configurado. A aplicação continua usando seu PostgreSQL."}
                      </p>
                      {source.integrator_configured &&
                        user?.origem === "local" && (
                          <ImportIntegrator
                            token={token}
                            connected={source.integrator_connected ?? false}
                            onImported={() => {
                              setCompanyRevision((value) => value + 1);
                              setTab("companies");
                            }}
                          />
                        )}
                      {source.integrator_configured &&
                        user?.origem !== "local" && (
                          <p className="footnote">
                            Para importar, entre com um administrador local. As
                            empresas e configurações da aplicação são
                            consultadas no PostgreSQL.
                          </p>
                        )}
                      {source.integrator_configured && (
                        <button
                          className="secondary"
                          disabled={!source.integrator_connected}
                          onClick={() => setTab("integrator")}
                        >
                          Consultar empresas do integrador
                        </button>
                      )}
                      <p className="footnote">
                        Para conectar o SQLite, configure SOURCE_DB_PATH e
                        reinicie. A consulta é somente leitura e não substitui o
                        PostgreSQL.
                      </p>
                    </div>
                    <h3>Configurações consultadas</h3>
                    <ul className="source-tables">
                      <li>
                        <strong>empresas</strong>
                        <span>Conta FLW e regras de conclusão automática</span>
                      </li>
                      <li>
                        <strong>tabulacoes_mapeamento</strong>
                        <span>Classificação FLW e ocorrência no CRM</span>
                      </li>
                      <li>
                        <strong>crms</strong>
                        <span>
                          Adapter, configuração e presença de segredos
                        </span>
                      </li>
                      <li>
                        <strong>camposintegracao</strong>
                        <span>Dados do CRM e chaves personalizadas FLW</span>
                      </li>
                    </ul>
                  </section>
                )
              )}
            </>
          )}
        </main>
        <footer>
          Intermedius <span>Configuração de IA e integrações FLW</span>
        </footer>
      </div>
    </div>
  );
}
