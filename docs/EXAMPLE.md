# What a redpen review looks like

This is real output from redpen's renderer for an example pull request. The summary is posted as the review body, and each finding is an inline comment on its line.

## The summary

<p align="center"><img src="img/card-example.svg" alt="redpen review: 2 findings, high risk" width="720"></p>

@meera, this PR adds a checkout total that applies coupon codes before tax. It also moves price rounding into one shared helper.

### What this could break

| Risk | Area | Why |
|---|---|---|
| High | Checkout page | A coupon larger than the cart makes the total negative. |
| Medium | Invoices | Invoices now round through the new helper, so old and new totals can differ by one paisa. |

### Findings

1. **Coupon can make the total negative.** Must fix, proven. `shop/cart.py:14`
2. **Rounding uses float math.** Should fix. `shop/money.py:6`

Proven means I wrote a test for the finding, ran it in an isolated sandbox, and the test failed.

<details><summary>Walkthrough of 2 files</summary>

| File | What changed |
|---|---|
| `shop/cart.py` | New `total()` applies coupons, then tax. |
| `shop/money.py` | New `round_paise()` helper used by cart and invoices. |

</details>

<sub>redpen. Reply to any comment to discuss it; `@redpen pause` stops reviews on this PR.</sub>

## An inline comment

**Must fix, proven · Coupon can make the total negative**

**Problem:** A ₹500 coupon on a ₹300 cart gives a total of -₹200, and the payment page tries to charge it.

**Fix:** Clamp the discounted amount at zero before adding tax.

**If we skip it:** Customers can check out for less than nothing; payment fails or refunds go wrong.

```suggestion
    subtotal = max(subtotal - coupon.amount, 0)
```

<details><summary>Proof: a test that fails while this bug exists</summary>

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
