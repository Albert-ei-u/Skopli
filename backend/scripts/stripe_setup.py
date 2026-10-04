r"""Create Skopli's three monthly plans in your Stripe account and print the settings to copy.

Put your secret key in backend/.env as STRIPE_SECRET_KEY=sk_test_... and run (from the backend folder):
    venv\Scripts\python scripts\stripe_setup.py
or pass the key directly:
    venv\Scripts\python scripts\stripe_setup.py sk_test_YOUR_FULL_KEY
Run once per Stripe mode (test, then live). Safe to run again: existing plans are found and reused.
The key itself is never printed.
"""
import sys
from pathlib import Path

import stripe

PLANS = [("solo", "Skopli Solo", 1900), ("pro", "Skopli Pro", 3900), ("studio", "Skopli Studio", 9900)]
ENV_FILE = Path(__file__).resolve().parent.parent / ".env"


def secret_key() -> str:
    key = sys.argv[1] if len(sys.argv) > 1 else ""
    if not key:
        from dotenv import dotenv_values
        key = (dotenv_values(ENV_FILE).get("STRIPE_SECRET_KEY") or "").strip()
    if not key.startswith(("sk_test_", "sk_live_")) or "..." in key or len(key) < 40:
        sys.exit(
            "No valid Stripe secret key found.\n"
            "Copy the full key from Stripe > Developers > API keys (Reveal), then either:\n"
            "  - add it to backend/.env as STRIPE_SECRET_KEY=sk_test_... and run this script again, or\n"
            "  - run: python scripts/stripe_setup.py sk_test_YOUR_FULL_KEY"
        )
    return key


def main():
    key = secret_key()
    mode = "TEST" if key.startswith("sk_test_") else "LIVE"
    print(f"Stripe {mode} mode (key ending ...{key[-4:]})")
    print()
    lines = []
    for plan, name, cents in PLANS:
        lookup = f"skopli_{plan}_monthly"
        found = stripe.Price.list(api_key=key, lookup_keys=[lookup], active=True, limit=1).data
        if found:
            price = found[0]
            print(f"  {name}: already exists ({price.id})")
        else:
            product = stripe.Product.create(api_key=key, name=name, metadata={"skopli_plan": plan})
            price = stripe.Price.create(api_key=key, product=product.id, unit_amount=cents, currency="usd",
                                        recurring={"interval": "month"}, lookup_key=lookup)
            print(f"  {name}: created ({price.id}, ${cents / 100:.0f}/month)")
        lines.append(f"STRIPE_PRICE_{plan.upper()}={price.id}")
    print()
    print("Add these to the backend environment (Render and backend/.env), next to STRIPE_SECRET_KEY:")
    print()
    print("\n".join(lines))


if __name__ == "__main__":
    main()
