import { FormEvent, useState } from "react";
import { api, ApiError } from "../api";
import type { DietType, Profile } from "../types";

const CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"];
const ALLERGENS = ["peanut", "tree_nut", "dairy", "gluten", "soy", "egg", "shellfish"];

export function ProfileView({
  profile,
  onUpdated,
}: {
  profile: Profile;
  onUpdated: (p: Profile) => void;
}) {
  const [name, setName] = useState(profile.name ?? "");
  const [city, setCity] = useState(profile.city);
  const [address, setAddress] = useState(profile.delivery_address ?? "");
  const [diet, setDiet] = useState<DietType>(profile.diet);
  const [allergens, setAllergens] = useState<string[]>(profile.allergens);
  const [budget, setBudget] = useState(profile.default_budget ? String(profile.default_budget) : "");
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const toggleAllergen = (a: string) =>
    setAllergens((prev) => (prev.includes(a) ? prev.filter((x) => x !== a) : [...prev, a]));

  const save = async (e: FormEvent) => {
    e.preventDefault();
    setMsg(null);
    setErr(null);
    setBusy(true);
    try {
      const updated = await api.updateProfile({
        name: name || null,
        city,
        delivery_address: address || null,
        diet,
        allergens,
        default_budget: budget ? Number(budget) : null,
      });
      onUpdated(updated);
      setMsg("Profile saved! Genie Shield rules updated immediately.");
    } catch (e2) {
      setErr(e2 instanceof ApiError ? e2.message : "Unable to update profile.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <form onSubmit={save} className="card stack" style={{ maxWidth: 620 }}>
      <h3 style={{ margin: 0 }}>Profile &amp; Safety Preferences</h3>
      <p className="muted" style={{ marginTop: 0 }}>
        Signed in as <strong>{profile.email}</strong>. These rules are enforced on the backend for both Genie and manual cart edits.
      </p>
      <div className="grid-2">
        <label className="field">
          Name
          <input className="input" value={name} onChange={(e) => setName(e.target.value)} />
        </label>
        <label className="field">
          City
          <select className="select" value={city} onChange={(e) => setCity(e.target.value)}>
            {CITIES.map((c) => <option key={c} value={c}>{c}</option>)}
          </select>
        </label>
      </div>
      <div className="grid-2">
        <label className="field">
          Diet
          <select className="select" value={diet} onChange={(e) => setDiet(e.target.value as DietType)}>
            <option value="veg">Vegetarian</option>
            <option value="jain">Jain</option>
            <option value="eggetarian">Eggetarian</option>
            <option value="nonveg">Non-Vegetarian</option>
          </select>
        </label>
        <label className="field">
          Default budget (₹)
          <input className="input" type="number" min={50} value={budget} onChange={(e) => setBudget(e.target.value)} placeholder="No limit" />
        </label>
      </div>
      <label className="field">
        Delivery address
        <input className="input" value={address} onChange={(e) => setAddress(e.target.value)} />
      </label>
      <div className="field">
        <span style={{ fontSize: "0.85rem", fontWeight: 600 }}>Allergens to block</span>
        <div className="row wrap" style={{ justifyContent: "flex-start" }}>
          {ALLERGENS.map((a) => (
            <button
              type="button"
              key={a}
              className={`chip ${allergens.includes(a) ? "badge-err" : ""}`}
              onClick={() => toggleAllergen(a)}
            >
              {a.replace("_", " ")}
            </button>
          ))}
        </div>
      </div>
      {msg && <div className="badge badge-ok" style={{ padding: 10, borderRadius: 10 }}>{msg}</div>}
      {err && <div className="badge badge-err" style={{ padding: 10, borderRadius: 10 }}>{err}</div>}
      <button type="submit" className="btn btn-primary" disabled={busy}>
        {busy ? "Saving..." : "Save Preferences"}
      </button>
    </form>
  );
}
