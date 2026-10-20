"""Crypto Transfer Cost Index: what one standard transfer costs, in USD, on each network.

Everything is measured live from public sources at run time:
- BTC / LTC fee rates: mempool.space / litecoinspace.org (sat/vB)
- EVM chains: each chain's public RPC (eth_feeHistory, eth_estimateGas on a real
  token transfer between two current holders taken from the latest Transfer logs)
- Base (OP Stack): L1 data fee from the GasPriceOracle predeploy
- Solana: protocol base fee + recent priority fees (RPC)
- Tron: energy estimate for a real USDT transfer (TronGrid) x chain energy price
- XRP: validated ledger base fee (rippled server_info)
- Prices: CoinGecko simple/price

Usage: python transfer_cost_index.py [--out results.json]
"""
import json
import statistics
import sys
import time
import urllib.request

UA = {'User-Agent': 'Mozilla/5.0', 'Content-Type': 'application/json'}
TRANSFER_TOPIC = '0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef'
BTC_VBYTES = 141  # typical 1-input, 2-output native SegWit (P2WPKH) payment


def http(url, data=None, timeout=30):
    body = json.dumps(data).encode() if data is not None else None
    req = urllib.request.Request(url, data=body, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def rpc(url, method, params):
    r = http(url, {'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params})
    if 'error' in r:
        raise RuntimeError(f'{method}: {r["error"]}')
    return r['result']


def evm_fee_per_gas(url):
    """Base fee of the next block + median priority fee of the last 10 blocks (wei)."""
    h = rpc(url, 'eth_feeHistory', ['0xa', 'latest', [50]])
    base = int(h['baseFeePerGas'][-1], 16)
    tips = [int(x[0], 16) for x in h.get('reward', []) if x]
    return base + (int(statistics.median(tips)) if tips else 0)


def erc20_transfer_gas(url, token):
    """Median eth_estimateGas for 1-unit transfers between current holders seen in recent logs."""
    latest = int(rpc(url, 'eth_blockNumber', []), 16)
    logs = []
    for span in (20, 5, 2):
        try:
            logs = rpc(url, 'eth_getLogs', [{'address': token, 'topics': [TRANSFER_TOPIC],
                                             'fromBlock': hex(latest - span), 'toBlock': hex(latest)}])
            break
        except RuntimeError:
            continue
    tried, gases = 0, []
    for lg in logs[::-1]:
        if len(gases) >= 5:
            break
        frm = '0x' + lg['topics'][1][-40:]
        to = '0x' + lg['topics'][2][-40:]
        if frm == to or int(frm, 16) == 0 or int(to, 16) == 0:
            continue
        bal = int(rpc(url, 'eth_call', [{'to': token, 'data': '0x70a08231' + frm[2:].rjust(64, '0')}, 'latest']), 16)
        if bal < 2:
            continue
        data = '0xa9059cbb' + to[2:].rjust(64, '0') + hex(1)[2:].rjust(64, '0')
        try:
            gases.append(int(rpc(url, 'eth_estimateGas', [{'from': frm, 'to': token, 'data': data}]), 16))
        except RuntimeError:
            tried += 1
            if tried > 8:
                break
    if not gases:
        raise RuntimeError('no estimable holder pair')
    return int(statistics.median(gases))


def op_l1_fee(url, tx_bytes):
    """OP Stack L1 data fee upper bound for a tx of tx_bytes (GasPriceOracle.getL1FeeUpperBound)."""
    data = '0xf1c7a58b' + hex(tx_bytes)[2:].rjust(64, '0')
    return int(rpc(url, 'eth_call', [{'to': '0x420000000000000000000000000000000000000F', 'data': data}, 'latest']), 16)


EVM = {
    'Ethereum': ('https://ethereum-rpc.publicnode.com', 'ethereum', 'ETH', 'USDT', '0xdAC17F958D2ee523a2206206994597C13D831ec7'),
    'Arbitrum One': ('https://arbitrum-one-rpc.publicnode.com', 'ethereum', 'ETH', 'USDT', '0xFd086bC7CD5C481DCC9C85ebE478A1C0b69FCbb9'),
    'Base': ('https://base-rpc.publicnode.com', 'ethereum', 'ETH', 'USDC', '0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913'),
    'Polygon PoS': ('https://polygon-bor-rpc.publicnode.com', 'polygon-ecosystem-token', 'POL', 'USDT', '0xc2132D05D31c914a87C6611C10748AEb04B58e8F'),
    'BNB Smart Chain': ('https://bsc-rpc.publicnode.com', 'binancecoin', 'BNB', 'USDT', '0x55d398326f99059fF775485246999027B3197955'),
}


def main():
    out_path = sys.argv[sys.argv.index('--out') + 1] if '--out' in sys.argv else None
    ids = 'bitcoin,litecoin,ethereum,polygon-ecosystem-token,binancecoin,solana,tron,ripple'
    px = {k: v['usd'] for k, v in http(f'https://api.coingecko.com/api/v3/simple/price?ids={ids}&vs_currencies=usd').items()}
    ts = time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime())
    rows, errors = [], []

    def add(network, asset, kind, units, fee_native, native, cg):
        rows.append({'network': network, 'asset': asset, 'transfer': kind, 'units': units,
                     'fee_native': fee_native, 'native': native, 'fee_usd': fee_native * px[cg]})

    for name, (api, cg, sym) in {'Bitcoin': ('https://mempool.space/api/v1/fees/recommended', 'bitcoin', 'BTC'),
                                 'Litecoin': ('https://litecoinspace.org/api/v1/fees/recommended', 'litecoin', 'LTC')}.items():
        try:
            f = http(api)
            for label, key in (('next block', 'fastestFee'), ('within ~1 hour', 'hourFee')):
                add(name, sym, f'{sym} payment, {label}', f"{f[key]} sat/vB x {BTC_VBYTES} vB",
                    f[key] * BTC_VBYTES / 1e8, sym, cg)
        except Exception as e:
            errors.append(f'{name}: {e}')

    for name, (url, cg, sym, tok, addr) in EVM.items():
        try:
            gp = evm_fee_per_gas(url)
            l1_native = op_l1_fee(url, 110) if name == 'Base' else 0
            l1_token = op_l1_fee(url, 170) if name == 'Base' else 0
            add(name, sym, f'{sym} transfer', f'21,000 gas at {gp / 1e9:.4g} gwei', (21000 * gp + l1_native) / 1e18, sym, cg)
            g = erc20_transfer_gas(url, addr)
            add(name, tok, f'{tok} token transfer', f'{g:,} gas at {gp / 1e9:.4g} gwei', (g * gp + l1_token) / 1e18, sym, cg)
        except Exception as e:
            errors.append(f'{name}: {e}')

    try:
        pf = rpc('https://api.mainnet-beta.solana.com', 'getRecentPrioritizationFees', [])
        med = statistics.median([p['prioritizationFee'] for p in pf]) if pf else 0
        # base fee 5,000 lamports per signature; priority fee in micro-lamports per CU, ~200k CU default budget
        lam = 5000 + med * 200_000 / 1e6
        add('Solana', 'SOL', 'SOL transfer', f'5,000 lamports base + median priority {med:g} µL/CU', lam / 1e9, 'SOL', 'solana')
        add('Solana', 'USDT', 'USDT token transfer (recipient account exists)', 'same signature fee as SOL', lam / 1e9, 'SOL', 'solana')
    except Exception as e:
        errors.append(f'Solana: {e}')

    try:
        params = {p['key']: p.get('value') for p in http('https://api.trongrid.io/wallet/getchainparameters')['chainParameter']}
        energy_price = params['getEnergyFee']  # sun per energy
        bw_price = params['getTransactionFee']  # sun per byte
        ev = http('https://api.trongrid.io/v1/contracts/TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t/events?event_name=Transfer&limit=20&only_confirmed=true')['data']
        energy = None
        for e in ev:
            frm, to = e['result']['from'], e['result']['to']
            to_hex = to[2:] if to.startswith('0x') else None
            if not to_hex:
                continue
            p = '0' * 24 + to_hex[-40:] + hex(1)[2:].rjust(64, '0')
            r = http('https://api.trongrid.io/wallet/triggerconstantcontract', {
                'owner_address': '41' + frm[-40:], 'contract_address': '41a614f803b6fd780986a42c78ec9c7f77e6ded13c',
                'function_selector': 'transfer(address,uint256)', 'parameter': p})
            if r.get('result', {}).get('result') and r.get('energy_used'):
                energy = r['energy_used']
                break
        if energy:
            sun = energy * energy_price + 345 * bw_price
            add('Tron', 'USDT', 'USDT token transfer (no staked energy)', f'{energy:,} energy at {energy_price} sun + 345 B bandwidth', sun / 1e6, 'TRX', 'tron')
        add('Tron', 'TRX', 'TRX transfer (daily free bandwidth used up)', f'~268 B at {bw_price} sun/B', 268 * bw_price / 1e6, 'TRX', 'tron')
    except Exception as e:
        errors.append(f'Tron: {e}')

    try:
        info = http('https://s1.ripple.com:51234/', {'method': 'server_info', 'params': [{}]})['result']['info']
        base = float(info['validated_ledger']['base_fee_xrp']) * info.get('load_factor', 1)
        add('XRP Ledger', 'XRP', 'XRP payment', f"base fee {info['validated_ledger']['base_fee_xrp']} XRP x load {info.get('load_factor', 1)}", base, 'XRP', 'ripple')
    except Exception as e:
        errors.append(f'XRP: {e}')

    res = {'measured_at': ts, 'prices_usd': px, 'rows': sorted(rows, key=lambda r: r['fee_usd']), 'errors': errors}
    s = json.dumps(res, indent=2)
    if out_path:
        open(out_path, 'w').write(s)
    print(s)


if __name__ == '__main__':
    main()
