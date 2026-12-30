"""Commodity market rules as code.

The path to a rule is the commodity, then the market or the subject:

    from commodities.power.delivery import EEX_GERMANY, ICE_BRITAIN, month
    from commodities.power.prices import average_price, capture_price, implied_price
    from commodities.power.settlement import fixed_for_floating
    from commodities.power.gb import SettlementPeriod, settlement_periods
    from commodities.power.gb.balancing import accepted_volumes, cashflow
    from commodities.power.gb.imbalance import system_price
    from commodities.gas.delivery import NBP, THE, TTF
    from commodities.gas.gb import GasDay, therms_to_mwh
    from commodities.gas.units import usd_per_mmbtu_to_eur_per_mwh

Every rule names its source. Instants are timezone-aware and come back in UTC.
"""
