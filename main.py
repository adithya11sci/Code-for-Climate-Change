"""
Kerala Bio-Circular Carbon Challenge 2025
Main Entry Point

This script orchestrates the complete workflow:
1. Generate sample datasets (if needed)
2. Run the carbon-aware optimizer
3. Output solution.csv and summary_metrics.json
4. Optionally launch the Streamlit dashboard
"""

import os
import sys
import argparse

# Add src to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'src'))


def check_data_exists():
    """Check if all required data files exist."""
    required_files = [
        'data/stp_registry.csv',
        'data/farm_locations.csv',
        'data/daily_weather_2025.csv',
        'data/daily_n_demand.csv',
        'data/planting_schedule_2025.csv'
    ]
    return all(os.path.exists(f) for f in required_files)


def generate_data():
    """Generate sample datasets."""
    print("\n" + "=" * 60)
    print("📊 Generating Sample Datasets")
    print("=" * 60)
    
    from src.data_generator import main as generate_main
    generate_main()


def run_optimizer():
    """Run the carbon-aware optimizer."""
    print("\n" + "=" * 60)
    print("🚀 Running Carbon-Aware Optimizer")
    print("=" * 60)
    
    from src.optimizer import CarbonAwareOptimizer
    
    optimizer = CarbonAwareOptimizer()
    solution_df, summary = optimizer.run_simulation()
    optimizer.save_results(solution_df, summary)
    
    return solution_df, summary


def launch_dashboard():
    """Launch the Streamlit dashboard."""
    print("\n" + "=" * 60)
    print("🖥️ Launching Dashboard")
    print("=" * 60)
    
    import subprocess
    subprocess.run(['streamlit', 'run', 'src/dashboard.py'])


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description='Kerala Bio-Circular Carbon Challenge 2025'
    )
    parser.add_argument(
        '--generate', '-g',
        action='store_true',
        help='Generate sample datasets'
    )
    parser.add_argument(
        '--optimize', '-o',
        action='store_true',
        help='Run the optimizer'
    )
    parser.add_argument(
        '--dashboard', '-d',
        action='store_true',
        help='Launch Streamlit dashboard'
    )
    parser.add_argument(
        '--all', '-a',
        action='store_true',
        help='Run complete pipeline (generate + optimize + dashboard)'
    )
    
    args = parser.parse_args()
    
    # Header
    print("\n" + "🌱" * 30)
    print("\n  Kerala Bio-Circular Carbon Challenge 2025")
    print("  Carbon-Aware Biosolid Logistics Optimization")
    print("\n" + "🌱" * 30)
    
    # If no args, run all
    if not any([args.generate, args.optimize, args.dashboard, args.all]):
        args.all = True
    
    # Execute requested operations
    if args.all or args.generate:
        if not check_data_exists() or args.generate:
            generate_data()
        else:
            print("\n✅ Data files already exist. Use --generate to regenerate.")
    
    if args.all or args.optimize:
        if not check_data_exists():
            print("\n⚠️ Data files not found. Generating first...")
            generate_data()
        run_optimizer()
    
    if args.all or args.dashboard:
        if not os.path.exists('output/solution.csv'):
            print("\n⚠️ Solution not found. Running optimizer first...")
            if not check_data_exists():
                generate_data()
            run_optimizer()
        launch_dashboard()
    
    print("\n✅ Done!")


if __name__ == '__main__':
    main()
