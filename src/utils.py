"""
Utility functions for Kerala Bio-Circular Carbon Challenge 2025
Handles actual competition data formats.
"""

import pandas as pd
import numpy as np
import json
from math import radians, sin, cos, sqrt, atan2
from datetime import datetime, timedelta
from typing import Dict, List, Tuple, Optional, Set
import os


def haversine_distance(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """
    Calculate the great-circle distance between two points on Earth.
    
    Args:
        lat1, lon1: Latitude and longitude of point 1
        lat2, lon2: Latitude and longitude of point 2
    
    Returns:
        Distance in kilometers
    """
    R = 6371  # Earth's radius in kilometers
    
    lat1, lon1, lat2, lon2 = map(radians, [lat1, lon1, lat2, lon2])
    
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    
    a = sin(dlat/2)**2 + cos(lat1) * cos(lat2) * sin(dlon/2)**2
    c = 2 * atan2(sqrt(a), sqrt(1-a))
    
    return R * c


def load_config(config_path: str = 'config.json') -> Dict:
    """Load configuration from JSON file and flatten nested structure."""
    with open(config_path, 'r') as f:
        raw_config = json.load(f)
    
    # Flatten nested config to simple key-value pairs for compatibility
    config = {}
    
    # Simulation metadata
    if 'simulation_metadata' in raw_config:
        config['year'] = raw_config['simulation_metadata'].get('year', 2025)
        config['region'] = raw_config['simulation_metadata'].get('region', 'Kerala')
    
    # Logistics constants
    if 'logistics_constants' in raw_config:
        lc = raw_config['logistics_constants']
        config['truck_capacity_tons'] = lc.get('truck_capacity_tons', 10)
        config['co2_emission_per_km'] = lc.get('diesel_emission_factor_kg_co2_per_km', 0.9)
    
    # Agronomic constants
    if 'agronomic_constants' in raw_config:
        ac = raw_config['agronomic_constants']
        config['nitrogen_content_per_ton'] = ac.get('nitrogen_content_kg_per_ton_biosolid', 25)
        config['carbon_credit_per_kg_nitrogen'] = ac.get('synthetic_n_offset_credit_kg_co2_per_kg_n', 5.0)
        config['carbon_credit_per_kg_biosolid'] = ac.get('soil_carbon_credit_kg_co2_per_kg_biosolid', 0.2)
        config['leaching_penalty_per_kg'] = ac.get('leaching_penalty_kg_co2_per_kg_excess_n', 10.0)
        config['nitrogen_buffer_percent'] = ac.get('nitrogen_buffer_percent', 10)
    
    # Environmental thresholds
    if 'environmental_thresholds' in raw_config:
        et = raw_config['environmental_thresholds']
        config['rain_lock_threshold_mm'] = et.get('rain_lock_threshold_mm', 30.0)
        config['rain_lock_days'] = et.get('forecast_window_days', 5)
        config['overflow_penalty_per_ton'] = et.get('stp_overflow_penalty_kg_co2_per_ton', 1000.0)
    
    # Store raw config too for reference
    config['_raw'] = raw_config
    
    return config


def load_all_datasets(data_dir: str = 'data') -> Dict[str, pd.DataFrame]:
    """
    Load all required datasets from the data directory.
    Handles actual competition data formats.
    
    Returns:
        Dictionary containing all DataFrames
    """
    datasets = {}
    
    # Load STP registry (columns: stp_id, daily_output_tons, storage_max_tons, lat, lon)
    stps = pd.read_csv(os.path.join(data_dir, 'stp_registry.csv'))
    # Rename columns for compatibility
    stps = stps.rename(columns={'lat': 'latitude', 'lon': 'longitude'})
    datasets['stps'] = stps
    
    # Load farm locations (columns: farm_id, zone, area_ha, lat, lon)
    farms = pd.read_csv(os.path.join(data_dir, 'farm_locations.csv'))
    farms = farms.rename(columns={'lat': 'latitude', 'lon': 'longitude', 'zone': 'weather_zone'})
    datasets['farms'] = farms
    
    # Load daily weather (columns: date, Kuttanad, Palakkad, Highlands, Coastal)
    # This is in wide format - zones as columns
    weather_wide = pd.read_csv(os.path.join(data_dir, 'daily_weather_2025.csv'))
    weather_wide['date'] = pd.to_datetime(weather_wide['date'])
    
    # Convert to long format: date, weather_zone, rainfall_mm
    zone_columns = [c for c in weather_wide.columns if c != 'date']
    weather = weather_wide.melt(
        id_vars=['date'],
        value_vars=zone_columns,
        var_name='weather_zone',
        value_name='rainfall_mm'
    )
    datasets['weather'] = weather
    datasets['weather_wide'] = weather_wide  # Keep wide format for quick lookup
    
    # Load nitrogen demand (columns: date, F_1000, F_1001, ..., F_1249)
    # This is in wide format - farms as columns
    n_demand_wide = pd.read_csv(os.path.join(data_dir, 'daily_n_demand.csv'))
    n_demand_wide['date'] = pd.to_datetime(n_demand_wide['date'])
    datasets['n_demand'] = n_demand_wide  # Keep wide format for efficient lookup
    
    # Load planting schedule (columns: farm_id, crop, plant_date, harvest_date)
    planting = pd.read_csv(os.path.join(data_dir, 'planting_schedule_2025.csv'))
    planting['plant_date'] = pd.to_datetime(planting['plant_date'])
    planting['harvest_date'] = pd.to_datetime(planting['harvest_date'])
    datasets['planting'] = planting
    
    return datasets


def compute_distance_matrix(stps: pd.DataFrame, farms: pd.DataFrame) -> pd.DataFrame:
    """
    Compute distance matrix between all STPs and farms.
    
    Returns:
        DataFrame with STP-Farm pairs and distances
    """
    distances = []
    
    for _, stp in stps.iterrows():
        for _, farm in farms.iterrows():
            dist = haversine_distance(
                stp['latitude'], stp['longitude'],
                farm['latitude'], farm['longitude']
            )
            distances.append({
                'stp_id': stp['stp_id'],
                'farm_id': farm['farm_id'],
                'distance_km': round(dist, 2)
            })
    
    return pd.DataFrame(distances)


def compute_rain_lock_calendar(
    weather: pd.DataFrame,
    config: Dict,
    weather_wide: pd.DataFrame = None
) -> Dict[Tuple[str, str], bool]:
    """
    Precompute rain-lock status for each (date, zone) combination.
    
    A delivery is blocked if rainfall exceeds threshold on any day 
    in the forecast window (delivery date to delivery date + forecast_window_days).
    
    Returns:
        Dictionary mapping (date_str, zone) -> is_safe (True = safe to deliver)
    """
    threshold = config.get('rain_lock_threshold_mm', 30.0)
    forecast_days = config.get('rain_lock_days', 5)
    
    # Use wide format for efficient lookup
    if weather_wide is not None:
        weather_df = weather_wide.copy()
        weather_df = weather_df.set_index('date')
        zones = [c for c in weather_df.columns]
    else:
        # Create pivot table from long format
        weather_df = weather.pivot(
            index='date',
            columns='weather_zone',
            values='rainfall_mm'
        )
        zones = weather['weather_zone'].unique()
    
    rain_lock_calendar = {}
    dates = sorted(weather_df.index)
    
    for date in dates:
        date_str = date.strftime('%Y-%m-%d') if hasattr(date, 'strftime') else str(date)[:10]
        
        for zone in zones:
            # Check rainfall for next forecast_days days
            is_safe = True
            for d in range(forecast_days):
                check_date = pd.Timestamp(date) + timedelta(days=d)
                if check_date in weather_df.index and zone in weather_df.columns:
                    rainfall = weather_df.loc[check_date, zone]
                    if rainfall > threshold:
                        is_safe = False
                        break
            
            rain_lock_calendar[(date_str, zone)] = is_safe
    
    return rain_lock_calendar


def get_farm_nitrogen_demand(
    n_demand: pd.DataFrame,
    farm_id: str,
    date: pd.Timestamp
) -> float:
    """
    Get nitrogen demand for a farm on a specific date.
    Returns demand in kg.
    """
    if farm_id not in n_demand.columns:
        return 0.0
    
    date_rows = n_demand[n_demand['date'] == date]
    if date_rows.empty:
        return 0.0
    
    return float(date_rows[farm_id].iloc[0])


def compute_active_farm_days(planting: pd.DataFrame) -> Dict[str, Set[str]]:
    """
    Compute which days each farm is active (has growing crops).
    
    Returns:
        Dictionary mapping farm_id -> set of active date strings
    """
    active_days = {}
    
    for farm_id in planting['farm_id'].unique():
        farm_schedule = planting[planting['farm_id'] == farm_id]
        active = set()
        
        for _, row in farm_schedule.iterrows():
            dates = pd.date_range(row['plant_date'], row['harvest_date'])
            for d in dates:
                active.add(d.strftime('%Y-%m-%d'))
        
        active_days[farm_id] = active
    
    return active_days


def get_nearest_stp(farm_id: str, distance_matrix: pd.DataFrame) -> str:
    """Get the nearest STP for a given farm."""
    farm_distances = distance_matrix[distance_matrix['farm_id'] == farm_id]
    nearest = farm_distances.loc[farm_distances['distance_km'].idxmin()]
    return nearest['stp_id']


def calculate_carbon_score(
    tons_delivered: float,
    distance_km: float,
    nitrogen_absorbed_kg: float,
    excess_nitrogen_kg: float,
    config: Dict
) -> float:
    """
    Calculate carbon credit score for a delivery.
    
    Positive:
        - Nitrogen absorption credit (synthetic fertilizer offset)
        - Biosolid application credit (soil carbon)
    
    Negative:
        - Transport emissions (diesel)
        - Leaching penalty for excess nitrogen
    """
    # Positive credits
    nitrogen_credit = nitrogen_absorbed_kg * config.get('carbon_credit_per_kg_nitrogen', 5.0)
    biosolid_credit = tons_delivered * 1000 * config.get('carbon_credit_per_kg_biosolid', 0.2)
    
    # Negative penalties
    transport_penalty = distance_km * config.get('co2_emission_per_km', 0.9)
    leaching_penalty = excess_nitrogen_kg * config.get('leaching_penalty_per_kg', 10.0)
    
    total_score = nitrogen_credit + biosolid_credit - transport_penalty - leaching_penalty
    
    return round(total_score, 2)


def calculate_efficiency_score(
    tons: float,
    distance_km: float,
    available_demand_kg: float,
    config: Dict
) -> float:
    """
    Calculate carbon efficiency score for a potential delivery.
    Used to rank and prioritize deliveries.
    """
    nitrogen_per_ton = config.get('nitrogen_content_per_ton', 25)
    nitrogen_delivered = tons * nitrogen_per_ton
    
    # Cap nitrogen to demand + buffer
    buffer = config.get('nitrogen_buffer_percent', 10) / 100
    max_nitrogen = available_demand_kg * (1 + buffer)
    nitrogen_absorbed = min(nitrogen_delivered, max_nitrogen)
    excess_nitrogen = max(0, nitrogen_delivered - max_nitrogen)
    
    return calculate_carbon_score(
        tons, distance_km, nitrogen_absorbed, excess_nitrogen, config
    )


def format_summary_metrics(
    total_deliveries: int,
    total_tons: float,
    total_carbon_credits: float,
    total_distance_km: float,
    overflow_events: int,
    rain_violations: int,
    config: Dict = None,
    total_nitrogen_absorbed: float = 0,
    total_excess_nitrogen: float = 0,
    total_overflow_tons: float = 0
) -> Dict:
    """Format summary metrics for output matching competition requirements."""
    
    # Calculate detailed breakdown if config provided
    if config:
        nitrogen_offset = total_nitrogen_absorbed * config.get('carbon_credit_per_kg_nitrogen', 5.0)
        soil_carbon = total_tons * 1000 * config.get('carbon_credit_per_kg_biosolid', 0.2)
        transport_emissions = total_distance_km * config.get('co2_emission_per_km', 0.9)
        leaching_penalty = total_excess_nitrogen * config.get('leaching_penalty_per_kg', 10.0)
        overflow_penalty = total_overflow_tons * config.get('overflow_penalty_per_ton', 1000.0)
    else:
        nitrogen_offset = soil_carbon = transport_emissions = leaching_penalty = overflow_penalty = 0
    
    return {
        'total_deliveries': int(total_deliveries),
        'total_tons_delivered': round(float(total_tons), 2),
        'net_carbon_credit_kg_co2_eq': round(float(total_carbon_credits), 2),
        'total_distance_traveled_km': round(float(total_distance_km), 2),
        
        # Carbon Credit Breakdown (as required)
        'carbon_breakdown': {
            'synthetic_fertilizer_offset': round(float(nitrogen_offset), 2),
            'soil_carbon_sequestration': round(float(soil_carbon), 2),
            'transport_emissions': round(float(-transport_emissions), 2),
            'leaching_penalty': round(float(-leaching_penalty), 2),
            'overflow_penalty': round(float(-overflow_penalty), 2)
        },
        
        # KPIs
        'kpis': {
            'average_carbon_per_delivery': round(
                float(total_carbon_credits) / max(total_deliveries, 1), 2
            ),
            'average_distance_per_delivery_km': round(
                float(total_distance_km) / max(total_deliveries, 1), 2
            ),
            'tons_per_delivery': round(
                float(total_tons) / max(total_deliveries, 1), 2
            ),
            'delivery_efficiency_score': round(
                (float(total_carbon_credits) + float(transport_emissions)) / max(total_deliveries, 1), 2
            ) if config else 0
        },
        
        # Constraint Compliance
        'constraint_compliance': {
            'overflow_events': int(overflow_events),
            'rain_lock_violations': int(rain_violations),
            'total_overflow_tons_lost': round(float(total_overflow_tons), 2)
        }
    }
