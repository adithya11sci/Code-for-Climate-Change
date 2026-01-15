"""
Carbon-Aware Optimizer Engine for Kerala Bio-Circular Carbon Challenge 2025

This module implements the core optimization logic that:
1. Simulates daily biosolid deliveries from 4 STPs to 250 farms
2. Applies rain-lock, nitrogen demand, and storage constraints
3. Maximizes carbon credits while preventing overflow
4. Generates solution.csv and summary_metrics.json
"""

import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from typing import Dict, List, Tuple, Optional
import json
from collections import defaultdict

from src.utils import (
    load_config, load_all_datasets, compute_distance_matrix,
    compute_rain_lock_calendar, compute_active_farm_days,
    get_nearest_stp, calculate_carbon_score, calculate_efficiency_score,
    format_summary_metrics
)


class CarbonAwareOptimizer:
    """
    Carbon-Aware Decision Engine for biosolid logistics optimization.
    
    Implements:
    - Just-in-time nitrogen delivery
    - Rain-lock compliance (5-day forecast window)
    - Overflow prevention
    - Carbon efficiency scoring
    """
    
    def __init__(self, config_path: str = 'config.json', data_dir: str = 'data'):
        """Initialize optimizer with configuration and datasets."""
        print("🌱 Initializing Carbon-Aware Optimizer...")
        
        # Load configuration
        self.config = load_config(config_path)
        
        # Load datasets
        self.datasets = load_all_datasets(data_dir)
        
        # Precompute distance matrix
        print("📏 Computing STP-Farm distance matrix...")
        self.distance_matrix = compute_distance_matrix(
            self.datasets['stps'], 
            self.datasets['farms']
        )
        
        # Build distance lookup cache
        self._distance_cache = {}
        for _, row in self.distance_matrix.iterrows():
            self._distance_cache[(row['stp_id'], row['farm_id'])] = row['distance_km']
        
        # Precompute rain-lock calendar
        print("🌧️ Computing rain-lock calendar...")
        self.rain_lock_calendar = compute_rain_lock_calendar(
            self.datasets['weather'],
            self.config,
            self.datasets.get('weather_wide')
        )
        
        # Precompute active farm days
        print("🌾 Computing active farm days...")
        self.active_farm_days = compute_active_farm_days(self.datasets['planting'])
        
        # Create farm-zone mapping
        self.farm_zones = dict(zip(
            self.datasets['farms']['farm_id'],
            self.datasets['farms']['weather_zone']
        ))
        
        # Build N-demand lookup for efficient access
        # Format: n_demand has date + farm columns (wide format)
        self.n_demand_df = self.datasets['n_demand'].set_index('date')
        
        # STP info lookup
        self.stp_daily_output = dict(zip(
            self.datasets['stps']['stp_id'],
            self.datasets['stps']['daily_output_tons']
        ))
        self.stp_max_capacity = dict(zip(
            self.datasets['stps']['stp_id'],
            self.datasets['stps']['storage_max_tons']
        ))
        
        # Initialize state variables
        self._reset_state()
        
        print(f"✅ Optimizer initialized!")
        print(f"   - STPs: {list(self.stp_daily_output.keys())}")
        print(f"   - Farms: {len(self.datasets['farms'])} total")
        print(f"   - Zones: {list(self.farm_zones.values())[:4]}...")
    
    def _reset_state(self):
        """Reset optimizer state for fresh simulation."""
        # STP storage levels
        self.stp_storage = {
            stp_id: 0.0 
            for stp_id in self.stp_daily_output
        }
        
        # Track nitrogen already delivered to each farm (per day)
        self.farm_nitrogen_received = defaultdict(float)
        
        # Metrics tracking
        self.total_carbon_credits = 0.0
        self.total_distance = 0.0
        self.overflow_events = 0
        self.rain_violations = 0
        self.total_nitrogen_absorbed = 0.0
        self.total_excess_nitrogen = 0.0
        self.total_overflow_tons = 0.0
        
        # Solution records
        self.deliveries = []
    
    def _get_daily_production(self, stp_id: str) -> float:
        """Get daily biosolid production for an STP."""
        return self.stp_daily_output.get(stp_id, 20)
    
    def _is_rain_safe(self, date_str: str, farm_id: str) -> bool:
        """Check if delivery to farm is safe (no rain-lock)."""
        zone = self.farm_zones.get(farm_id, 'Kuttanad')
        return self.rain_lock_calendar.get((date_str, zone), True)
    
    def _is_farm_active(self, date_str: str, farm_id: str) -> bool:
        """Check if farm has active crops on this date."""
        return date_str in self.active_farm_days.get(farm_id, set())
    
    def _get_nitrogen_demand(self, date: pd.Timestamp, farm_id: str) -> float:
        """Get nitrogen demand for a farm on a specific date."""
        try:
            if date in self.n_demand_df.index and farm_id in self.n_demand_df.columns:
                val = self.n_demand_df.loc[date, farm_id]
                return float(val) if pd.notna(val) else 0.0
        except:
            pass
        return 0.0
    
    def _get_distance(self, stp_id: str, farm_id: str) -> float:
        """Get distance between STP and farm."""
        return self._distance_cache.get((stp_id, farm_id), 999)
    
    def _get_eligible_farms(self, date_str: str, date: pd.Timestamp, strict_demand: bool = True) -> List[str]:
        """Get list of farms eligible for delivery on this date.
        
        Args:
            strict_demand: If True, only return farms with actual N demand
        """
        eligible = []
        
        for farm_id in self.datasets['farms']['farm_id']:
            # Check rain safety (critical constraint)
            if not self._is_rain_safe(date_str, farm_id):
                continue
            
            # Check nitrogen demand
            demand = self._get_nitrogen_demand(date, farm_id)
            
            if demand > 0:
                # Farm has demand - check if it can accept more
                buffer = self.config.get('nitrogen_buffer_percent', 10) / 100
                max_nitrogen = demand * (1 + buffer)
                received = self.farm_nitrogen_received[farm_id]
                if received < max_nitrogen:
                    eligible.append(farm_id)
            elif not strict_demand:
                # Only allow farms without demand if strict_demand is False
                # (used for overflow emergencies only)
                eligible.append(farm_id)
        
        return eligible
    
    def _calculate_delivery_score(
        self, 
        stp_id: str, 
        farm_id: str, 
        tons: float,
        date: pd.Timestamp
    ) -> float:
        """Calculate carbon efficiency score for a potential delivery."""
        distance = self._get_distance(stp_id, farm_id)
        demand = self._get_nitrogen_demand(date, farm_id)
        buffer = self.config.get('nitrogen_buffer_percent', 10) / 100
        available_demand = max(0, demand * (1 + buffer) - self.farm_nitrogen_received[farm_id])
        
        return calculate_efficiency_score(
            tons, distance, available_demand, self.config
        )
    
    def _get_best_deliveries(
        self, 
        date: pd.Timestamp,
        date_str: str,
        eligible_farms: List[str],
        stp_id: str,
        available_tons: float
    ) -> List[Tuple[float, str, float]]:
        """
        Get ranked deliveries for an STP - STRICTLY demand-driven.
        Only delivers what farms actually need (with 10% buffer).
        
        Returns:
            List of (score, farm_id, tons) sorted by score descending
        """
        truck_capacity = self.config.get('truck_capacity_tons', 10)
        nitrogen_per_ton = self.config.get('nitrogen_content_per_ton', 25)
        buffer = self.config.get('nitrogen_buffer_percent', 10) / 100
        
        deliveries = []
        
        for farm_id in eligible_farms:
            demand = self._get_nitrogen_demand(date, farm_id)
            
            # STRICT: Only deliver to farms with actual demand
            if demand <= 0:
                continue
                
            max_nitrogen = demand * (1 + buffer)
            
            # How much nitrogen can farm accept?
            received = self.farm_nitrogen_received[farm_id]
            remaining_capacity_kg = max(0, max_nitrogen - received)
            
            if remaining_capacity_kg <= 0:
                continue
            
            # Convert to tons of biosolid
            max_tons_for_farm = remaining_capacity_kg / nitrogen_per_ton if nitrogen_per_ton > 0 else 0
            
            # Determine delivery amount - cap at what farm needs
            tons = min(truck_capacity, available_tons, max_tons_for_farm)
            
            if tons > 0.01:  # Even small deliveries matter for precision
                score = self._calculate_delivery_score(stp_id, farm_id, tons, date)
                distance = self._get_distance(stp_id, farm_id)
                
                # Prioritize: high demand farms that are close
                # Score = demand_remaining / distance (higher is better)
                priority_score = remaining_capacity_kg / (distance + 1)
                deliveries.append((priority_score, farm_id, tons))
        
        # Sort by priority score descending
        deliveries.sort(key=lambda x: x[0], reverse=True)
        
        return deliveries
    
    def _execute_delivery(
        self, 
        date_str: str, 
        date: pd.Timestamp,
        stp_id: str, 
        farm_id: str, 
        tons: float
    ):
        """Execute a delivery and update state."""
        # Update STP storage
        self.stp_storage[stp_id] -= tons
        
        # Calculate nitrogen delivered
        nitrogen_per_ton = self.config.get('nitrogen_content_per_ton', 25)
        nitrogen_delivered = tons * nitrogen_per_ton
        
        # Get demand and calculate absorption
        demand = self._get_nitrogen_demand(date, farm_id)
        buffer = self.config.get('nitrogen_buffer_percent', 10) / 100
        max_nitrogen = demand * (1 + buffer)
        
        received = self.farm_nitrogen_received[farm_id]
        nitrogen_absorbed = min(nitrogen_delivered, max(0, max_nitrogen - received))
        excess_nitrogen = max(0, nitrogen_delivered - (max_nitrogen - received))
        
        # Update farm nitrogen received
        self.farm_nitrogen_received[farm_id] += nitrogen_delivered
        
        # Calculate carbon score
        distance = self._get_distance(stp_id, farm_id)
        carbon_score = calculate_carbon_score(
            tons, distance, nitrogen_absorbed, excess_nitrogen, self.config
        )
        
        # Update metrics
        self.total_carbon_credits += carbon_score
        self.total_distance += distance
        self.total_nitrogen_absorbed += nitrogen_absorbed
        self.total_excess_nitrogen += excess_nitrogen
        
        # Record delivery
        self.deliveries.append({
            'date': date_str,
            'stp_id': stp_id,
            'farm_id': farm_id,
            'tons_delivered': round(tons, 2)
        })
    
    def _handle_overflow_risk(self, date_str: str, date: pd.Timestamp, stp_id: str, all_farms: List[str]) -> int:
        """Handle potential overflow by forcing deliveries."""
        max_capacity = self.stp_max_capacity[stp_id]
        threshold = 0.85  # Alert at 85% capacity
        deliveries_made = 0
        
        if self.stp_storage[stp_id] < max_capacity * threshold:
            return 0  # No overflow risk
        
        # Force deliveries to nearest farms
        truck_capacity = self.config.get('truck_capacity_tons', 10)
        
        # Get ALL rain-safe farms sorted by distance
        farm_distances = []
        for farm_id in all_farms:
            if self._is_rain_safe(date_str, farm_id):
                distance = self._get_distance(stp_id, farm_id)
                farm_distances.append((distance, farm_id))
        farm_distances.sort()
        
        # Deliver to closest farms until storage is below 70%
        target_level = max_capacity * 0.7
        for distance, farm_id in farm_distances:
            if self.stp_storage[stp_id] <= target_level:
                break
            
            available = self.stp_storage[stp_id]
            tons = min(truck_capacity, available)
            
            if tons > 0.5:
                self._execute_delivery(date_str, date, stp_id, farm_id, tons)
                deliveries_made += 1
        
        return deliveries_made
    
    def simulate_day(self, date: datetime) -> int:
        """
        Simulate one day of operations.
        
        Returns:
            Number of deliveries made
        """
        date_str = date.strftime('%Y-%m-%d')
        date_ts = pd.Timestamp(date)
        deliveries_made = 0
        
        # Reset daily farm nitrogen tracking
        self.farm_nitrogen_received.clear()
        
        # Add daily production to each STP
        for stp_id in self.stp_storage:
            production = self._get_daily_production(stp_id)
            self.stp_storage[stp_id] += production
            
            # Check for overflow
            max_cap = self.stp_max_capacity[stp_id]
            if self.stp_storage[stp_id] > max_cap:
                overflow = self.stp_storage[stp_id] - max_cap
                self.stp_storage[stp_id] = max_cap
                self.overflow_events += 1
                self.total_overflow_tons += overflow
                
                # Apply overflow penalty
                penalty = overflow * self.config.get('overflow_penalty_per_ton', 1000)
                self.total_carbon_credits -= penalty
                print(f"❌ Overflow at {stp_id}: {overflow:.1f} tons lost!")
        
        # STRATEGY: Delivery is almost always better than overflow
        # - Delivering with N absorbed: +280 CO2/ton
        # - Delivering with full leaching: -95 CO2/ton  
        # - Overflow: -1000 CO2/ton
        # => Always deliver if rain-safe, prioritize farms with demand
        
        # Get all rain-safe farms
        all_farms = list(self.datasets['farms']['farm_id'])
        rain_safe_farms = [f for f in all_farms if self._is_rain_safe(date_str, f)]
        
        # Farms with demand get priority
        farms_with_demand = self._get_eligible_farms(date_str, date_ts, strict_demand=True)
        
        # Process each STP
        for stp_id in self.stp_storage:
            available = self.stp_storage[stp_id]
            if available < 0.1:
                continue
            
            truck_capacity = self.config.get('truck_capacity_tons', 10)
            daily_production = self._get_daily_production(stp_id)
            
            # STEP 1: Deliver to farms with actual N demand first (best carbon value)
            best_deliveries = self._get_best_deliveries(
                date_ts, date_str, farms_with_demand, stp_id, available
            )
            for score, farm_id, tons in best_deliveries:
                if self.stp_storage[stp_id] < tons:
                    continue
                self._execute_delivery(date_str, date_ts, stp_id, farm_id, tons)
                deliveries_made += 1
            
            # STEP 2: Deliver to any rain-safe farm to prevent overflow
            # Target: Keep storage below 80% to avoid overflow risk
            max_capacity = self.stp_max_capacity[stp_id]
            target_storage = max_capacity * 0.5  # Keep at 50% to have buffer
            
            if self.stp_storage[stp_id] > target_storage:
                # Sort by distance (minimize transport penalty)
                farm_distances = []
                for farm_id in rain_safe_farms:
                    dist = self._get_distance(stp_id, farm_id)
                    farm_distances.append((dist, farm_id))
                farm_distances.sort()
                
                # Deliver to closest farms
                for dist, farm_id in farm_distances:
                    if self.stp_storage[stp_id] <= target_storage:
                        break
                    
                    tons = min(truck_capacity, self.stp_storage[stp_id])
                    if tons > 0.5:
                        self._execute_delivery(date_str, date_ts, stp_id, farm_id, tons)
                        deliveries_made += 1
        
        return deliveries_made
    
    def run_simulation(self, year: int = 2025) -> Tuple[pd.DataFrame, Dict]:
        """
        Run full year simulation.
        
        Returns:
            - Solution DataFrame
            - Summary metrics dictionary
        """
        print("\n" + "=" * 60)
        print("🚀 Starting Full Year Simulation")
        print("=" * 60)
        
        self._reset_state()
        
        start_date = datetime(year, 1, 1)
        end_date = datetime(year, 12, 31)
        current_date = start_date
        
        total_days = (end_date - start_date).days + 1
        
        while current_date <= end_date:
            day_num = (current_date - start_date).days + 1
            
            # Progress update every month
            if day_num == 1 or current_date.day == 1:
                print(f"📅 Processing {current_date.strftime('%B %Y')}...")
            
            deliveries = self.simulate_day(current_date)
            current_date += timedelta(days=1)
        
        # Create solution DataFrame
        solution_df = pd.DataFrame(self.deliveries)
        
        # Calculate summary metrics with full carbon breakdown
        summary = format_summary_metrics(
            total_deliveries=len(self.deliveries),
            total_tons=solution_df['tons_delivered'].sum() if len(solution_df) > 0 else 0,
            total_carbon_credits=self.total_carbon_credits,
            total_distance_km=self.total_distance,
            overflow_events=self.overflow_events,
            rain_violations=self.rain_violations,
            config=self.config,
            total_nitrogen_absorbed=self.total_nitrogen_absorbed,
            total_excess_nitrogen=self.total_excess_nitrogen,
            total_overflow_tons=self.total_overflow_tons
        )
        
        print("\n" + "=" * 60)
        print("✅ Simulation Complete!")
        print("=" * 60)
        print(f"📊 Total Deliveries: {summary['total_deliveries']}")
        print(f"📦 Total Tons: {summary['total_tons_delivered']:.2f}")
        print(f"🌿 Net Carbon Credits: {summary['net_carbon_credit_kg_co2_eq']:.2f} kg CO₂ eq")
        print(f"🚛 Total Distance: {summary['total_distance_traveled_km']:.2f} km")
        print(f"⚠️ Overflow Events: {summary['constraint_compliance']['overflow_events']}")
        print("=" * 60)
        
        return solution_df, summary
    
    def save_results(
        self, 
        solution_df: pd.DataFrame, 
        summary: Dict,
        solution_path: str = 'output/solution.csv',
        summary_path: str = 'output/summary_metrics.json'
    ):
        """Save simulation results to files."""
        import os
        
        # Create output directory
        os.makedirs(os.path.dirname(solution_path), exist_ok=True)
        
        # Add id column to match sample_submission format
        if not solution_df.empty:
            solution_df = solution_df.reset_index(drop=True)
            solution_df.insert(0, 'id', range(len(solution_df)))
        
        # Save solution CSV
        solution_df.to_csv(solution_path, index=False)
        print(f"💾 Solution saved to {solution_path}")
        
        # Save summary JSON
        with open(summary_path, 'w') as f:
            json.dump(summary, f, indent=2)
        print(f"💾 Summary saved to {summary_path}")


def main():
    """Main entry point for optimizer."""
    optimizer = CarbonAwareOptimizer()
    solution_df, summary = optimizer.run_simulation()
    optimizer.save_results(solution_df, summary)


if __name__ == '__main__':
    main()
