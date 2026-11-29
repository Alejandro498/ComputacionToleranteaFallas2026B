import { Link } from "react-router-dom";
import { formatMoney, swatchIndex, type Product } from "../api";

type Props = {
  product: Product;
  stock?: number | null;
};

export function ProductCard({ product, stock }: Props) {
  return (
    <Link to={`/product/${encodeURIComponent(product.sku)}`} className="product-tile">
      <div
        className={`product-media swatch-${swatchIndex(product.sku)}`}
        data-sku={product.sku}
      />
      <div className="product-meta">
        <h3>{product.name}</h3>
        <div className="price">{formatMoney(product.price)}</div>
        {stock != null ? (
          <div className="stock">{stock > 0 ? `${stock} en stock` : "Sin stock"}</div>
        ) : null}
      </div>
    </Link>
  );
}
