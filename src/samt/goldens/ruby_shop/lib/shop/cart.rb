module Shop
  class Cart
    def initialize
      @items = []
    end

    def add(item)
      @items << item
    end

    def total
      Pricing.round(@items.sum(&:price))
    end

    def self.build(items)
      cart = new
      items.each { |item| cart.add(item) }
      cart
    end
  end
end
