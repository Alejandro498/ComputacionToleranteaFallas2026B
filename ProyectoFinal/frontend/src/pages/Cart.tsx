import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import * as api from "../api";
import { useAuth } from "../auth";
import { useCart } from "../cart";

export function Cart() {
  const { items, total, setQuantity, remove, clear } = useCart();
  const { token, username } = useAuth();
  const navigate = useNavigate();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<api.Order[]>([]);

  async function checkout() {
    if (!token || !username) {
      navigate("/login", { state: { from: "/cart" } });
      return;
    }
    setBusy(true);
    setError(null);
    const created: api.Order[] = [];
    try {
      for (const item of items) {
        const order = await api.createOrder(token, {
          sku: item.sku,
          quantity: item.quantity,
          customer_id: username,
        });
        created.push(order);
      }
      clear();
      setDone(created);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Checkout falló");
      if (created.length > 0) {
        // Algunas líneas sí se crearon: limpia carrito y muestra resultado parcial.
        clear();
        setDone(created);
      }
    } finally {
      setBusy(false);
    }
  }

  if (done.length > 0 && items.length === 0) {
    return (
      <section className="section">
        <div className="panel stack">
          <h2 style={{ fontFamily: "var(--font-display)", margin: 0 }}>Pedido enviado</h2>
          <p style={{ color: "var(--ink-soft)", margin: 0 }}>
            Las órdenes quedaron en estado <strong>reserved</strong> mientras payments
            procesa el cobro de forma asíncrona.
          </p>
          <ul>
            {done.map((o) => (
              <li key={o.id}>
                {o.sku} × {o.quantity} — {api.formatMoney(o.total)} —{" "}
                <span className={`status ${o.status}`}>{o.status}</span>
              </li>
            ))}
          </ul>
          <div style={{ display: "flex", gap: "0.75rem", flexWrap: "wrap" }}>
            <Link to="/orders" className="btn btn-primary">
              Ver mis pedidos
            </Link>
            <Link to="/catalog" className="btn btn-ghost">
              Seguir comprando
            </Link>
          </div>
        </div>
      </section>
    );
  }

  return (
    <section className="section">
      <div className="section-head">
        <div>
          <h2>Carrito</h2>
          <p>Al confirmar, cada línea crea una orden en orders-service vía el gateway.</p>
        </div>
      </div>

      {items.length === 0 ? (
        <div className="panel">
          <p className="empty" style={{ padding: 0 }}>
            Tu carrito está vacío.
          </p>
          <Link to="/catalog" className="btn btn-primary">
            Ir al catálogo
          </Link>
        </div>
      ) : (
        <div className="panel">
          {items.map((item) => (
            <div className="cart-line" key={item.sku}>
              <div className={`thumb swatch-${api.swatchIndex(item.sku)}`} />
              <div>
                <h3>{item.name}</h3>
                <div style={{ color: "var(--ink-soft)" }}>
                  {item.sku} · {api.formatMoney(item.price)}
                </div>
                <div className="cart-actions">
                  <button
                    type="button"
                    onClick={() => setQuantity(item.sku, item.quantity - 1)}
                    aria-label="Menos"
                  >
                    −
                  </button>
                  <span>{item.quantity}</span>
                  <button
                    type="button"
                    onClick={() => setQuantity(item.sku, item.quantity + 1)}
                    aria-label="Más"
                  >
                    +
                  </button>
                  <button type="button" onClick={() => remove(item.sku)}>
                    Quitar
                  </button>
                </div>
              </div>
              <strong>{api.formatMoney(item.price * item.quantity)}</strong>
            </div>
          ))}

          <div className="cart-summary">
            <div>
              <div style={{ color: "var(--ink-soft)", fontSize: "0.9rem" }}>Total estimado</div>
              <strong style={{ fontSize: "1.35rem" }}>{api.formatMoney(total)}</strong>
            </div>
            <button type="button" className="btn btn-accent" disabled={busy} onClick={checkout}>
              {busy ? "Creando órdenes…" : token ? "Confirmar pedido" : "Entrar y pagar"}
            </button>
          </div>
          {error ? <p className="error">{error}</p> : null}
        </div>
      )}
    </section>
  );
}
