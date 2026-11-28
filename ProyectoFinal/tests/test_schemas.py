"""Schema validation tests."""

import os
import sys

import pytest
from pydantic import ValidationError

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from shared.schemas import OrderCreate, ProductCreate  # noqa: E402


def test_product_requires_positive_price():
    with pytest.raises(ValidationError):
        ProductCreate(sku="A", name="x", price=-1)


def test_order_quantity_positive():
    order = OrderCreate(sku="SKU-1", quantity=2)
    assert order.quantity == 2
    with pytest.raises(ValidationError):
        OrderCreate(sku="SKU-1", quantity=0)
