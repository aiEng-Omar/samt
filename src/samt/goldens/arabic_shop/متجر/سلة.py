"""سلة المشتريات."""

from متجر.ثمن import سعر


class سلة:
    def __init__(self) -> None:
        self.منتجات: list[str] = []

    def أضف(self, منتج: str) -> None:
        self.منتجات.append(منتج)


def حساب_المجموع(السلة: سلة) -> float:
    return sum(سعر(منتج) for منتج in السلة.منتجات)
