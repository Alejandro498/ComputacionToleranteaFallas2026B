import { Navigate, Route, Routes } from "react-router-dom";
import { Nav } from "./components/Nav";
import { Cart } from "./pages/Cart";
import { Catalog } from "./pages/Catalog";
import { Home } from "./pages/Home";
import { Login } from "./pages/Login";
import { Orders } from "./pages/Orders";
import { Product } from "./pages/Product";

export default function App() {
  return (
    <div className="app-shell">
      <Nav />
      <main className="main">
        <Routes>
          <Route path="/" element={<Home />} />
          <Route path="/catalog" element={<Catalog />} />
          <Route path="/product/:sku" element={<Product />} />
          <Route path="/cart" element={<Cart />} />
          <Route path="/orders" element={<Orders />} />
          <Route path="/login" element={<Login />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </main>
      <footer className="footer">
        <div>
          <strong>FARO</strong> — storefront del e-commerce tolerante a fallas
        </div>
        <div>API vía gateway · pedidos asíncronos · JWT en el borde</div>
      </footer>
    </div>
  );
}
