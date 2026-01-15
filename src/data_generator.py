"""
Data Generator for Kerala Bio-Circular Carbon Challenge 2025
Generates realistic synthetic datasets for testing the optimization system.
"""

import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import json
import os

def generate_farm_locations(num_farms=250, output_path='data/farm_locations.csv'):
    """Generate farm locations across Kerala with weather zones."""
    np.random.seed(42)
    
    # Kerala bounding box approximately
    lat_min, lat_max = 8.2, 12.8
    lon_min, lon_max = 74.8, 77.4
    
    # Weather zones based on regions
    zones = ['ZONE_NORTH', 'ZONE_CENTRAL', 'ZONE_SOUTH', 'ZONE_COASTAL', 'ZONE_HIGHLAND']
    
    farms = []
    for i in range(1, num_farms + 1):
        lat = np.random.uniform(lat_min, lat_max)
        lon = np.random.uniform(lon_min, lon_max)
        
        # Assign zone based on latitude and longitude
        if lat > 11.0:
            zone = 'ZONE_NORTH'
        elif lat > 10.0:
            zone = 'ZONE_CENTRAL' if lon > 76.0 else 'ZONE_COASTAL'
        elif lat > 9.0:
            zone = 'ZONE_HIGHLAND' if lon > 76.5 else 'ZONE_CENTRAL'
        else:
            zone = 'ZONE_SOUTH'
        
        farms.append({
            'farm_id': f'FARM_{i:03d}',
            'latitude': round(lat, 4),
            'longitude': round(lon, 4),
            'weather_zone': zone
        })
    
    df = pd.DataFrame(farms)
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    df.to_csv(output_path, index=False)
    print(f"Generated {num_farms} farm locations -> {output_path}")
    return df


def generate_daily_weather(year=2025, output_path='data/daily_weather_2025.csv'):
    """Generate daily weather data for all zones."""
    np.random.seed(123)
    
    zones = ['ZONE_NORTH', 'ZONE_CENTRAL', 'ZONE_SOUTH', 'ZONE_COASTAL', 'ZONE_HIGHLAND']
    start_date = datetime(year, 1, 1)
    end_date = datetime(year, 12, 31)
    
    dates = pd.date_range(start=start_date, end=end_date)
    
    weather_data = []
    for date in dates:
        day_of_year = date.timetuple().tm_yday
        
        # Simulate monsoon patterns (June-September has higher rainfall)
        is_monsoon = 150 <= day_of_year <= 270
        is_pre_monsoon = 90 <= day_of_year < 150
        
        for zone in zones:
            # Base rainfall varies by zone
            base_rainfall = {
                'ZONE_NORTH': 5,
                'ZONE_CENTRAL': 4,
                'ZONE_SOUTH': 6,
                'ZONE_COASTAL': 8,
                'ZONE_HIGHLAND': 10
            }[zone]
            
            # Seasonal adjustment
            if is_monsoon:
                rainfall = np.random.exponential(base_rainfall * 4)
                # Sometimes heavy rain
                if np.random.random() < 0.15:
                    rainfall += np.random.uniform(30, 80)
            elif is_pre_monsoon:
                rainfall = np.random.exponential(base_rainfall * 2)
                if np.random.random() < 0.08:
                    rainfall += np.random.uniform(20, 50)
            else:
                rainfall = np.random.exponential(base_rainfall)
            
            weather_data.append({
                'date': date.strftime('%Y-%m-%d'),
                'weather_zone': zone,
                'rainfall_mm': round(max(0, rainfall), 1)
            })
    
    df = pd.DataFrame(weather_data)
    df.to_csv(output_path, index=False)
    print(f"Generated weather data for {year} -> {output_path}")
    return df


def generate_nitrogen_demand(num_farms=250, year=2025, output_path='data/daily_n_demand.csv'):
    """Generate daily nitrogen demand for each farm."""
    np.random.seed(456)
    
    start_date = datetime(year, 1, 1)
    end_date = datetime(year, 12, 31)
    dates = pd.date_range(start=start_date, end=end_date)
    
    demand_data = []
    for farm_id in range(1, num_farms + 1):
        farm_name = f'FARM_{farm_id:03d}'
        
        # Base demand varies by farm size
        base_demand = np.random.uniform(5, 25)  # kg N per day
        
        for date in dates:
            day_of_year = date.timetuple().tm_yday
            
            # Seasonal variation (higher during growing seasons)
            seasonal_factor = 1.0
            if 30 <= day_of_year <= 120:  # Rabi season
                seasonal_factor = 1.3
            elif 150 <= day_of_year <= 270:  # Kharif season
                seasonal_factor = 1.5
            
            # Daily variation
            daily_var = np.random.uniform(0.8, 1.2)
            
            demand = base_demand * seasonal_factor * daily_var
            
            demand_data.append({
                'date': date.strftime('%Y-%m-%d'),
                'farm_id': farm_name,
                'nitrogen_demand_kg': round(demand, 2)
            })
    
    df = pd.DataFrame(demand_data)
    df.to_csv(output_path, index=False)
    print(f"Generated nitrogen demand data -> {output_path}")
    return df


def generate_planting_schedule(num_farms=250, year=2025, output_path='data/planting_schedule_2025.csv'):
    """Generate planting and harvest schedules for farms."""
    np.random.seed(789)
    
    crops = ['Rice', 'Coconut', 'Rubber', 'Banana', 'Vegetables', 'Spices', 'Tea', 'Coffee']
    
    schedule_data = []
    for farm_id in range(1, num_farms + 1):
        farm_name = f'FARM_{farm_id:03d}'
        
        # Each farm has 1-3 crops per year
        num_crops = np.random.randint(1, 4)
        selected_crops = np.random.choice(crops, num_crops, replace=False)
        
        for crop in selected_crops:
            # Determine planting window based on crop type
            if crop in ['Rice', 'Vegetables']:
                # Two seasons
                seasons = [
                    (np.random.randint(15, 45), 90),   # Rabi
                    (np.random.randint(150, 180), 120)  # Kharif
                ]
            elif crop in ['Coconut', 'Rubber', 'Tea', 'Coffee']:
                # Year-round with main season
                seasons = [(1, 365)]
            else:
                # Single season
                start_day = np.random.randint(30, 200)
                duration = np.random.randint(90, 150)
                seasons = [(start_day, duration)]
            
            for start_day, duration in seasons:
                plant_date = datetime(year, 1, 1) + timedelta(days=start_day - 1)
                harvest_date = plant_date + timedelta(days=duration)
                
                # Ensure within year
                if harvest_date.year > year:
                    harvest_date = datetime(year, 12, 31)
                
                schedule_data.append({
                    'farm_id': farm_name,
                    'crop': crop,
                    'planting_date': plant_date.strftime('%Y-%m-%d'),
                    'harvest_date': harvest_date.strftime('%Y-%m-%d')
                })
    
    df = pd.DataFrame(schedule_data)
    df.to_csv(output_path, index=False)
    print(f"Generated planting schedule -> {output_path}")
    return df


def generate_sample_submission(output_path='data/sample_submission.csv'):
    """Generate sample submission format."""
    sample = pd.DataFrame({
        'date': ['2025-01-01', '2025-01-01', '2025-01-02'],
        'source_stp': ['STP_001', 'STP_002', 'STP_001'],
        'destination_farm': ['FARM_001', 'FARM_050', 'FARM_025'],
        'tons_delivered': [10.0, 8.5, 10.0]
    })
    sample.to_csv(output_path, index=False)
    print(f"Generated sample submission format -> {output_path}")
    return sample


def main():
    """Generate all datasets."""
    print("=" * 60)
    print("Kerala Bio-Circular Carbon Challenge - Data Generator")
    print("=" * 60)
    
    # Create data directory
    os.makedirs('data', exist_ok=True)
    
    # Generate all datasets
    generate_farm_locations()
    generate_daily_weather()
    generate_nitrogen_demand()
    generate_planting_schedule()
    generate_sample_submission()
    
    print("\n✅ All datasets generated successfully!")
    print("=" * 60)


if __name__ == '__main__':
    main()
