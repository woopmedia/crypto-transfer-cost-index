
# Crypto Transfer Cost Index (1 December 2026)

What one standard transfer cost, in US dollars, on ten blockchain networks, measured live on 1 December 2026 at 01:00 UTC.

Published by Cryptsy: https://cryptsy.com/crypto-transfer-fees/

## Files
- crypto-transfer-cost-index-2026-12-01.csv: one row per network and transfer type (fee in the native coin and in USD).
- prices-usd-2026-12-01.csv: CoinGecko USD prices used for conversion.
- transfer_cost_index.py: the script that took the measurement (Python standard library only).
- chart.png: the published chart.

Previous measurement: crypto-transfer-cost-index-2026-10-19.csv and prices-usd-2026-10-19.csv, kept in earlier versions of this record and in the repository history.

## Method
- Bitcoin and Litecoin: recommended fee rates from mempool.space and litecoinspace.org, times a typical 141 vB native SegWit payment.
- Ethereum, Arbitrum One, Base, Polygon PoS, BNB Smart Chain: base fee plus median priority fee from each chain's public RPC (eth_feeHistory), and eth_estimateGas on a real token transfer between current holders. Base adds the OP Stack L1 data fee from the GasPriceOracle.
- Solana: 5,000 lamport base fee plus the median recent priority fee.
- Tron: energy estimate for a real USDT transfer (TronGrid) times the chain energy price, for a wallet with no staked energy; includes the dynamic energy surcharge.
- XRP Ledger: validated ledger base fee times the load factor.
- Prices: CoinGecko simple price at measurement time.

Fees change minute to minute. This is a single snapshot, not an average.

## License
CC BY 4.0. Free to reuse with attribution and a link to https://cryptsy.com/crypto-transfer-fees/

## Citation
Archived with a DOI on Zenodo: https://doi.org/10.5281/zenodo.24702944

Source and live version: [Crypto Transfer Cost Index on Cryptsy](https://cryptsy.com/crypto-transfer-fees/)
