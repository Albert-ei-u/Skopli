"""Create Skopli's three monthly plans in your Stripe account and print the settings to copy.

Run once per Stripe mode (test, then live):
    venv\Scripts\python scripts\stripe_setup.py sk_test_...
Safe to run again: existing Skopli plans are found by their lookup key and reused.
"""
import sys

import stripe

PLANS = [("solo", "Skopli Solo", 1900), ("pro", "Skopli Pro", 3900), ("studio", "Skopli Studio", 9900)]


def main():
    if len(sys.argv) != 2 or not sys.argv[1].startswith(("sk_test_", "sk_live_")):
        sys.exit("Usage: python scripts/stripe_setup.py sk_test_...   (your Stripe secret key)")
    key = sys.argv[1]
    print(f"Stripe {'TEST' if key.startswith('sk_test_') else 'LIVE'} mode\n")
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
    print("\nAdd these to the backend environment (Render / backend/.env):\n")
    print(f"STRIPE_SECRET_KEY={key}")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
