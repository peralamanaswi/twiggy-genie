import { useEffect, useState } from "react";
import { api, ApiError } from "../api";
import type { Dish, Profile, Restaurant } from "../types";

const CITIES = ["", "Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"];
const CUISINES = ["", "South Indian", "North Indian", "Chinese", "Biryani", "Street Food", "Healthy", "Desserts", "Seafood"];

export function ExploreView({
  profile,
  onAddDish,
}: {
  profile: Profile;
  onAddDish: (dishId: string) => Promise<void>;
}) {
  const [city, setCity] = useState(profile.city);
  const [cuisine, setCuisine] = useState("");
  const [maxPrice, setMaxPrice] = useState("");
  const [applySafety, setApplySafety] = useState(true);
  const [restaurants, setRestaurants] = useState<Restaurant[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [menuOpen, setMenuOpen] = useState<{ restaurant: Restaurant; dishes: Dish[] } | null>(null);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.searchRestaurants({
        city: city || undefined,
        cuisine: cuisine || undefined,
        diet: applySafety ? profile.diet : undefined,
        exclude_allergens: applySafety && profile.allergens.length > 0 ? profile.allergens.join(",") : undefined,
        max_price: maxPrice ? Number(maxPrice) : undefined,
        only_open: true,
        user_lat: profile.address_lat ?? undefined,
        user_lng: profile.address_lng ?? undefined,
        page_size: 40,
      });
      setRestaurants(res.items);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load restaurants.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [city, cuisine, applySafety]);

  const openMenu = async (r: Restaurant) => {
    setError(null);
    try {
      const res = await api.getMenu(r.id, {
        diet: applySafety ? profile.diet : undefined,
        exclude_allergens: applySafety && profile.allergens.length > 0 ? profile.allergens.join(",") : undefined,
        max_price: maxPrice ? Number(maxPrice) : undefined,
        user_lat: profile.address_lat ?? undefined,
        user_lng: profile.address_lng ?? undefined,
        user_city: profile.city,
      });
      setMenuOpen({ restaurant: res.restaurant, dishes: res.dishes });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to load menu.");
    }
  };

  return (
    <div className="stack">
      <div className="card-flat row wrap" style={{ alignItems: "flex-end" }}>
        <label className="field" style={{ minWidth: 140, flex: 1 }}>
          City
          <select className="select" value={city} onChange={(e) => setCity(e.target.value)}>
            {CITIES.map((c) => <option key={c} value={c}>{c || "All cities"}</option>)}
          </select>
        </label>
        <label className="field" style={{ minWidth: 150, flex: 1 }}>
          Cuisine
          <select className="select" value={cuisine} onChange={(e) => setCuisine(e.target.value)}>
            {CUISINES.map((c) => <option key={c} value={c}>{c || "All cuisines"}</option>)}
          </select>
        </label>
        <label className="field" style={{ minWidth: 120 }}>
          Max ₹
          <input className="input" type="number" min={50} placeholder="Any" value={maxPrice} onChange={(e) => setMaxPrice(e.target.value)} />
        </label>
        <label style={{ display: "flex", gap: 6, alignItems: "center", fontSize: "0.85rem", paddingBottom: 8 }}>
          <input type="checkbox" checked={applySafety} onChange={(e) => setApplySafety(e.target.checked)} />
          Apply my diet filter ({profile.diet})
        </label>
        <button className="btn btn-primary" onClick={load}>Filter</button>
      </div>

      {error && <div className="badge badge-err" style={{ padding: 10, borderRadius: 10 }}>{error}</div>}
      {loading ? (
        <p className="muted">Loading restaurants...</p>
      ) : restaurants.length === 0 ? (
        <div className="card-flat muted">No open restaurants matched your filters.</div>
      ) : (
        <div className="rec-grid">
          {restaurants.map((r) => (
            <div key={r.id} className="card-flat stack" style={{ gap: 8 }}>
              <div className="dish-art">
                <span>🍽️</span>
                <span className="badge badge-ok">★ {r.rating}</span>
              </div>
              <div className="row">
                <strong>{r.name}</strong>
                <span className="badge">{r.id}</span>
              </div>
              <div className="muted" style={{ fontSize: "0.82rem" }}>
                {r.cuisine} · {r.city} · {r.estimated_eta_minutes ?? "—"} min
              </div>
              <div className="row muted" style={{ fontSize: "0.78rem" }}>
                <span>{r.open_hours}</span>
                <span>{r.distance_km !== null ? `${r.distance_km} km` : ""}</span>
              </div>
              <button className="btn btn-sm btn-primary" onClick={() => openMenu(r)}>
                View Menu
              </button>
            </div>
          ))}
        </div>
      )}

      {menuOpen && (
        <div className="modal-backdrop" onClick={() => setMenuOpen(null)}>
          <div className="modal-box" onClick={(e) => e.stopPropagation()}>
            <div className="row">
              <div>
                <h3 style={{ margin: 0 }}>{menuOpen.restaurant.name}</h3>
                <div className="muted">{menuOpen.restaurant.cuisine} · {menuOpen.restaurant.city} · ★ {menuOpen.restaurant.rating}</div>
              </div>
              <button className="btn btn-sm" onClick={() => setMenuOpen(null)}>Close</button>
            </div>
            <div className="badge badge-warn mt-2" style={{ borderRadius: 8, padding: "6px 10px" }}>
              Listed allergen tags only. Full ingredient lists and kitchen cross-contact information are unavailable.
            </div>
            <div className="stack mt-3">
              {menuOpen.dishes.map((d) => {
                const blocked = d.allergens.some((a) => profile.allergens.includes(a));
                return (
                  <div key={d.id} className="card-flat row wrap">
                    <div style={{ flex: 1, minWidth: 180 }}>
                      <div style={{ fontWeight: 700 }}>{d.name} <span className="badge">{d.id}</span></div>
                      <div className="row wrap mt-2" style={{ justifyContent: "flex-start" }}>
                        <span className={`badge ${d.veg_type === "veg" ? "badge-ok" : d.veg_type === "egg" ? "badge-warn" : "badge-err"}`}>
                          {d.veg_type}
                        </span>
                        {d.jain_friendly && <span className="badge badge-ok">Jain</span>}
                        <span className="badge">Spice {d.spice_level}/5</span>
                        <span className="badge">~{d.eta_minutes ?? d.prep_minutes} min</span>
                        {d.allergens.length > 0 && (
                          <span className={`badge ${blocked ? "badge-err" : "badge-warn"}`}>
                            Allergens: {d.allergens.join(", ")}
                          </span>
                        )}
                      </div>
                    </div>
                    <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                      <strong>₹{d.price}</strong>
                      <button
                        className="btn btn-sm btn-primary"
                        onClick={() => onAddDish(d.id)}
                      >
                        Add
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
