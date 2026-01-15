"""Simple runner for optimizer"""
import sys
sys.stdout.reconfigure(encoding='utf-8')

from src.optimizer import CarbonAwareOptimizer

print("Starting optimizer...")
opt = CarbonAwareOptimizer()

print("Running simulation...")
solution_df, metrics = opt.run_simulation(2025)

# Save using built-in method (adds id column)
opt.save_results(solution_df, metrics)

print("=" * 50)
print("RESULTS")
print("=" * 50)
print(f"Deliveries: {metrics['total_deliveries']}")
print(f"Tons: {metrics['total_tons_delivered']}")
print(f"Carbon: {metrics['net_carbon_credit_kg_co2_eq']:,.0f} kg CO2")
print(f"Overflow events: {metrics['constraint_compliance']['overflow_events']}")
print(f"Overflow tons: {metrics['constraint_compliance']['total_overflow_tons_lost']}")
print("=" * 50)
