import { useEffect, useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import * as api from "../api";
import { useCart } from "../cart";

export function Product() {
  const { sku = "" } = useParams();
  const { add } = useCart();
  const [product, setProduct] = useState<api.Product | null>(null);
  const [stock, setStock] = useState<number | null>(null);
  const [qty, setQty] = useState(1);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const p = await api.getProduct(sku);
        if (cancelled) return;
        setProduct(p);
        try {
          const s = await api.getStock(sku);
          if (!cancelled) setStock(s.quantity);
        } catch {
          if (!cancelled) setStock(0);
        }
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : "Error");
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [sku]);

  useEffect(() => {
    if (!toast) return;
    const t = window.setTimeout(() => setToast(null), 2200);
    return () => window.clearTimeout(t);
  }, [toast]);

  function onAdd(e: FormEvent) {
    e.preventDefault();
    if (!product) return;
    add(product, qty);
    setToast("Añadido al carrito");
  }

  if (error) {
    return (
      <section className="section">
        <p className="error">{error}</p>
        <Link to="/catalog" className="btn btn-ghost">
          Volver al catálogo
        </Link>
      </section>
    );
  }

  if (!product) {
    return (
      <section className="section">
        <p className="loading">Cargando producto…</p>
      </section>
    );
  }

  return (
    <section className="section">
      <div className="detail-layout">
        <div
          className={`detail-media product-media swatch-${api.swatchIndex(product.sku)}`}
          data-sku={product.sku}
        />
        <div className="detail-copy panel">
          <div className="sku">{product.sku}</div>
          <h1>{product.name}</h1>
          <p style={{ fontSize: "1.35rem", fontWeight: 700, margin: "0 0 1rem" }}>
            {api.formatMoney(product.price)}
          </p>
          <p style={{ color: "var(--ink-soft)", lineHeight: 1.55 }}>{product.description}</p>
          <p className="stock" style={{ marginTop: "1rem" }}>
            {stock == null
              ? "Consultando stock…"
              : stock > 0
                ? `${stock} unidades disponibles`
                : "Sin stock"}
          </p>
          <form onSubmit={onAdd}>
            <div className="qty-row">
              <label htmlFor="qty">Cantidad</label>
              <input
                id="qty"
                type="number"
                min={1}
                max={stock ?? 99}
                value={qty}
                onChange={(e) => setQty(Math.max(1, Number(e.target.value) || 1))}
              />
            </div>
            <button
              type="submit"
              className="btn btn-accent"
              disabled={stock !== null && stock < 1}
            >
              Añadir al carrito
            </button>
          </form>
        </div>
      </div>
      {toast ? <div className="toast">{toast}</div> : null}
    </section>
  );
}
