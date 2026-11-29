import { useEffect, useState } from "react";
import * as api from "../api";
import { ProductCard } from "../components/ProductCard";

export function Catalog() {
  const [products, setProducts] = useState<api.Product[]>([]);
  const [stockMap, setStockMap] = useState<Record<string, number>>({});
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const items = await api.listProducts();
        if (cancelled) return;
        setProducts(items);
        const stocks = await Promise.all(
          items.map(async (p) => {
            try {
              const s = await api.getStock(p.sku);
              return [p.sku, s.quantity] as const;
            } catch {
              return [p.sku, 0] as const;
            }
          }),
        );
        if (cancelled) return;
        setStockMap(Object.fromEntries(stocks));
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : "Error");
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <section className="section">
      <div className="section-head">
        <div>
          <h2>Catálogo</h2>
          <p>Productos servidos por catalog-service; disponibilidad desde inventory-service.</p>
        </div>
      </div>
      {loading ? <p className="loading">Cargando…</p> : null}
      {error ? <p className="error">{error}</p> : null}
      {!loading && !error && products.length === 0 ? (
        <p className="empty">Aún no hay productos en el catálogo.</p>
      ) : null}
      <div className="product-grid">
        {products.map((p) => (
          <ProductCard key={p.sku} product={p} stock={stockMap[p.sku]} />
        ))}
      </div>
    </section>
  );
}
