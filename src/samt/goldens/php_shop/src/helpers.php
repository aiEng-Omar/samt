<?php

namespace Shop;

function money(float $amount): string
{
    return number_format($amount, 2);
}
