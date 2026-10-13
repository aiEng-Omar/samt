module Shop
  module Pricing
    def self.round(amount)
      (amount * 100).round / 100.0
    end
  end
end
