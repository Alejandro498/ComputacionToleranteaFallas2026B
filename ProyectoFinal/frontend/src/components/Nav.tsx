import { useEffect, useState } from "react";
import { Link, NavLink } from "react-router-dom";
import { useAuth } from "../auth";
import { useCart } from "../cart";

export function Nav() {
  const { username, logout } = useAuth();
  const { count } = useCart();
  const [scrolled, setScrolled] = useState(false);

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 12);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  return (
    <header className={`site-nav${scrolled ? " is-scrolled" : ""}`}>
      <Link to="/" className="brand">
        FA<span>RO</span>
      </Link>
      <nav className="nav-links">
        <NavLink to="/catalog" className={({ isActive }) => (isActive ? "active" : "")}>
          Catálogo
        </NavLink>
        <NavLink
          to="/orders"
          className={({ isActive }) => `hide-sm${isActive ? " active" : ""}`}
        >
          Pedidos
        </NavLink>
        <NavLink to="/cart" className={({ isActive }) => (isActive ? "active nav-cta" : "nav-cta")}>
          Carrito
          {count > 0 ? <span className="badge">{count}</span> : null}
        </NavLink>
        {username ? (
          <>
            <span className="hide-sm" style={{ opacity: 0.7 }}>
              {username}
            </span>
            <button type="button" className="btn btn-ghost" onClick={logout}>
              Salir
            </button>
          </>
        ) : (
          <Link to="/login" className="btn btn-primary">
            Entrar
          </Link>
        )}
      </nav>
    </header>
  );
}
