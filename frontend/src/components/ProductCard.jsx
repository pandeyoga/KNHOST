import { Plus } from "lucide-react";
import { formatCurrency, formatQty } from "../utils/formatters";

export function ProductCard({ product, onAdd, onInspect }) {
  const lowStock = product.available_qty <= 40;
  
  return (
    <article data-testid={`product-card-${product.id}`} className="product-card">
      <button 
        data-testid={`product-image-button-${product.id}`} 
        className="block w-full text-left" 
        onClick={() => onInspect(product)}
      >
        <img 
          data-testid={`product-image-${product.id}`} 
          src={product.image} 
          alt={product.name} 
          className="product-image" 
        />
      </button>
      <div className="p-3">
        <div className="mb-2 flex items-start justify-between gap-2">
          <div className="min-w-0">
            <p 
              data-testid={`product-sku-${product.id}`} 
              className="text-fs-12 font-bold text-kn-action"
            >
              {product.sku}
            </p>
            <h3 
              data-testid={`product-name-${product.id}`} 
              className="mt-0.5 text-fs-14 font-semibold leading-tight line-clamp-2"
            >
              {product.name}
            </h3>
          </div>
          <span 
            data-testid={`product-grade-${product.id}`} 
            className="rounded-md bg-black px-1.5 py-0.5 text-fs-12 font-bold text-white"
          >
            {product.grade}
          </span>
        </div>
        <div className="grid grid-cols-3 gap-1.5 text-center">
          <div className="rounded-md border border-kn-divider bg-kn-neutral-soft px-1.5 py-1">
            <p className="text-fs-12 font-bold text-kn-text-2">Avail</p>
            <p 
              data-testid={`product-available-${product.id}`} 
              className="text-fs-13 font-bold text-kn-success-text"
            >
              {formatQty(product.available_qty)}
            </p>
          </div>
          <div className="rounded-md border border-kn-divider bg-kn-neutral-soft px-1.5 py-1">
            <p className="text-fs-12 font-bold text-kn-text-2">Resv</p>
            <p 
              data-testid={`product-reserved-${product.id}`} 
              className="text-fs-13 font-bold text-kn-special-text"
            >
              {formatQty(product.reserved_qty)}
            </p>
          </div>
          <div className="rounded-md border border-kn-divider bg-kn-neutral-soft px-1.5 py-1">
            <p className="text-fs-12 font-bold text-kn-text-2">Harga</p>
            <p 
              data-testid={`product-price-${product.id}`} 
              className="text-fs-12 font-bold tabular-nums"
            >
              {formatCurrency(product.price)}
            </p>
          </div>
        </div>
        <div className="mt-2 flex items-center justify-between gap-2">
          <span 
            data-testid={`product-stock-badge-${product.id}`} 
            className={`status-pill ${lowStock ? "status-waiting_approval" : "status-confirmed"}`}
          >
            {lowStock ? "Low stock" : "Ready"}
          </span>
          <button 
            data-testid={`add-to-cart-button-${product.id}`} 
            className="primary-button" 
            onClick={() => onAdd(product)}
          >
            <Plus size={13} /> Reserve
          </button>
        </div>
      </div>
    </article>
  );
}
