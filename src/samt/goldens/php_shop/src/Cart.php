<?php

namespace Shop;

final class Cart
{
    /** @var Priced[] */
    private array $items = [];

    public function add(Priced $item): void
    {
        $this->items[] = $item;
    }

    public function total(): float
    {
        $sum = 0.0;
        foreach ($this->items as $item) {
            $sum += $item->price();
        }
        return $sum;
    }
}
