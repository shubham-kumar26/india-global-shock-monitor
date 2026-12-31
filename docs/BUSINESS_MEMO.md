# Memo: India's Crude Oil Supplier Concentration and Oil-Price Exposure

*Role focus: Business Analyst. Findings come from the India Global Shock Monitor. Recommendations are my hypotheses, not tested conclusions.*

## Summary
India's crude imports have become concentrated in one supplier, and Indian stocks respond very differently to oil prices. Both are risks a business can plan for.

## What the data shows
- **Supplier concentration:** Russia's share of India's crude import value rose from 2% to about 31% (2025). The top five suppliers are Russia, Iraq, Saudi Arabia, the UAE and the USA. The concentration index (HHI) rose sharply from 2023.
- **Import bill:** The dashboard shows October 2026 crude imports of US$17.97 bn, up 59.2% on a year earlier, and US$159.6 bn over the last 12 months (recent months are provisional and get revised).
- **Oil sensitivity (624 weeks):** ONGC and Oil India tend to gain when Brent rises. Asian Paints and HPCL tend to lose.
- **Risk models:** Sector turbulence can be flagged with a test AUC of 0.70. Price direction cannot be predicted better than chance.

## Recommendations (hypotheses to test)
1. **Monitor supplier share every month.** A supplier above a set threshold (for example 30%) should trigger a review. *Assumption: concentration raises supply and sanctions risk.*
2. **Treat paint, aviation and refining-margin businesses as oil-sensitive.** Plan input costs and hedging around Brent moves. *Assumption: the weekly relationship holds in future periods.*
3. **Use the turbulence flag for risk review, not for trading.** It indicates when to look closely, not which way prices will go.
4. **Do not rely on any direction forecast.** Testing showed it adds nothing.

## Risks and limits
- Correlation is not causation, and past oil sensitivity may change.
- Recent trade months are revised.
- The model has no data on contracts, discounts or shipping costs.
- This is research, not investment advice.

## Next steps
- Add suppliers' shares by product grade.
- Test the concentration threshold against past supply shocks.
