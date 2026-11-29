import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import * as api from "../api";
import { ProductCard } from "../components/ProductCard";

export function Home() {
  const [products, setProducts] = useState<api.Product[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .listProducts()
      .then((items) => setProducts(items.slice(0, 4)))
      .catch((err: Error) => setError(err.message));
  }, []);

  return (
    <>
      <section className="hero">
        <div className="hero-copy">
          <div className="hero-kicker">Objetos cotidianos</div>
          <h1>
            FARO
            <br />
            sigue encendido
          </h1>
          <p>
            Tienda de objetos útiles con pedidos en tiempo real: catálogo,
            inventario y cobro asíncrono detrás de un API Gateway.
          </p>
          <div className="hero-actions">
            <Link to="/catalog" className="btn btn-primary">
              Ver catálogo
            </Link>
            <Link to="/orders" className="btn btn-ghost">
              Mis pedidos
            </Link>
          </div>
        </div>
        <div className="hero-visual" aria-hidden="true" />
      </section>

      <section className="section">
        <div className="section-head">
          <div>
            <h2>Selección abierta</h2>
            <p>Piezas listas para pedir. El stock se consulta al inventario en vivo.</p>
          </div>
          <Link to="/catalog" className="btn btn-ghost">
            Todo el catálogo
          </Link>
        </div>
        {error ? <p className="error">{error}</p> : null}
        {!error && products.length === 0 ? <p className="loading">Cargando productos…</p> : null}
        <div className="product-grid">
          {products.map((p) => (
            <ProductCard key={p.sku} product={p} />
          ))}
        </div>
      </section>
    </>
  );
}
