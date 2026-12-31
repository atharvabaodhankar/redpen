# What a redpen review looks like

Real output of redpen's renderer for an example PR. The summary is posted as the review body; each finding is an inline comment on its line.

---

## The summary

<p align="center"><img src="img/card-example.svg" alt="redpen review: 2 findings, high risk" width="720"></p>

Hey @meera 👋 This PR adds a checkout total that applies coupon codes before tax. It also moves price rounding into one shared helper.

### ⚠️ What this could break

| Risk | Area | Why |
|:-:|---|---|
| 🔴 high | Checkout page | A coupon larger than the cart makes the total negative. |
| 🟠 medium | Invoices | Invoices now round through the new helper, so old and new totals can differ by one paisa. |

### 🔍 Findings

1. 🔴 Must fix 🧪: **Coupon can make the total negative** `shop/cart.py:14`
2. 🟠 Should fix: **Rounding uses float math** `shop/money.py:6`

🧪 = proven: I wrote a test for it, ran it in an isolated sandbox, and the test fails. Proven: 1 of 2.

<details><summary>📂 Walkthrough · 2 files</summary>

| File | What changed |
|---|---|
| `shop/cart.py` | New `total()` applies coupons, then tax. |
| `shop/money.py` | New `round_paise()` helper used by cart and invoices. |

</details>

<sub>✒️ redpen · reply with a question to chat · `@redpen pause` stops reviews on this PR</sub>

---

## An inline comment

**🔴 Must fix · 🧪 Proven · Coupon can make the total negative**

**Problem:** A ₹500 coupon on a ₹300 cart gives a total of -₹200, and the payment page tries to charge it.

**Fix:** Clamp the discounted amount at zero before adding tax.

**If we skip it:** Customers can check out for less than nothing; payment fails or refunds go wrong.

```suggestion
    subtotal = max(subtotal - coupon.amount, 0)
```

<details><summary>🧪 I ran a test in a sandbox and it fails while this bug exists</summary>

`redpen_proofs/test_coupon.py`

```python
from shop.cart import total

def test_coupon_bigger_than_cart():
    assert total(items=[300], coupon=500) == 0
```

Output:

```
F
>       assert total(items=[300], coupon=500) == 0
E       assert -200 == 0
1 failed in 0.02s
```

</details>
