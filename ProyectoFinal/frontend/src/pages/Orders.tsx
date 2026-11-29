import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import * as api from "../api";
import { useAuth } from "../auth";

export function Orders() {
  const { token, username, loading: authLoading } = useAuth();
  const navigate = useNavigate();
  const [orders, setOrders] = useState<api.Order[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (authLoading) return;
    if (!token) {
      navigate("/login", { state: { from: "/orders" } });
      return;
    }
    let cancelled = false;
    let timer: number | undefined;

    const load = async () => {
      try {
        const all = await api.listOrders(token);
        if (cancelled) return;
        setOrders(all);
        setError(null);
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : "Error");
      } finally {
        if (!cancelled) setLoading(false);
      }
    };

    void load();
    timer = window.setInterval(load, 4000);
    return () => {
      cancelled = true;
      if (timer) window.clearInterval(timer);
    };
  }, [token, authLoading, navigate]);

  const mine = useMemo(
    () => orders.filter((o) => !username || o.customer_id === username),
    [orders, username],
  );

  return (
    <section className="section">
      <div className="section-head">
        <div>
          <h2>Mis pedidos</h2>
          <p>
            Se actualizan solos mientras el pago asíncrono pasa de{" "}
            <em>reserved</em> a <em>paid</em> o <em>failed</em>.
          </p>
        </div>
        <Link to="/catalog" className="btn btn-ghost">
          Catálogo
        </Link>
      </div>

      <div className="panel">
        {loading ? <p className="loading">Cargando pedidos…</p> : null}
        {error ? <p className="error">{error}</p> : null}
        {!loading && !error && mine.length === 0 ? (
          <p className="empty" style={{ padding: 0 }}>
            Todavía no tienes pedidos.{" "}
            <Link to="/catalog">Empieza en el catálogo</Link>.
          </p>
        ) : null}
        {mine.length > 0 ? (
          <table className="table">
            <thead>
              <tr>
                <th>Orden</th>
                <th>Producto</th>
                <th>Total</th>
                <th>Estado</th>
                <th>Creada</th>
              </tr>
            </thead>
            <tbody>
              {mine.map((o) => (
                <tr key={o.id}>
                  <td style={{ fontFamily: "monospace", fontSize: "0.85rem" }}>
                    {o.id.slice(0, 8)}…
                  </td>
                  <td>
                    {o.sku} × {o.quantity}
                  </td>
                  <td>{api.formatMoney(o.total)}</td>
                  <td>
                    <span className={`status ${o.status}`}>{o.status}</span>
                  </td>
                  <td>{new Date(o.created_at).toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : null}
      </div>
    </section>
  );
}
