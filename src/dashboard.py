"""
Streamlit Dashboard for Kerala Bio-Circular Carbon Challenge 2025

Interactive visualization dashboard featuring:
- Real-time simulation metrics
- Delivery map visualization
- Carbon credit analysis
- STP storage monitoring
"""

import streamlit as st
import pandas as pd
import numpy as np
import plotly.express as px
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import json
import os
from datetime import datetime

# Page configuration
st.set_page_config(
    page_title="Kerala Bio-Circular Carbon Dashboard",
    page_icon="🌱",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Custom CSS
st.markdown("""
<style>
    .main-header {
        font-size: 2.5rem;
        font-weight: bold;
        color: #2E7D32;
        text-align: center;
        margin-bottom: 1rem;
    }
    .metric-card {
        background: linear-gradient(135deg, #E8F5E9 0%, #C8E6C9 100%);
        border-radius: 10px;
        padding: 1rem;
        margin: 0.5rem 0;
    }
    .stMetric {
        background-color: #f0f9f0;
        border-radius: 10px;
        padding: 10px;
    }
</style>
""", unsafe_allow_html=True)


@st.cache_data
def load_solution_data():
    """Load solution and summary data."""
    solution_path = 'output/solution.csv'
    summary_path = 'output/summary_metrics.json'
    
    solution_df = None
    summary = None
    
    if os.path.exists(solution_path):
        solution_df = pd.read_csv(solution_path)
        solution_df['date'] = pd.to_datetime(solution_df['date'])
    
    if os.path.exists(summary_path):
        with open(summary_path, 'r') as f:
            summary = json.load(f)
    
    return solution_df, summary


@st.cache_data
def load_location_data():
    """Load STP and farm location data."""
    stps = pd.read_csv('data/stp_registry.csv')
    farms = pd.read_csv('data/farm_locations.csv')
    return stps, farms


@st.cache_data
def load_config():
    """Load configuration."""
    with open('config.json', 'r') as f:
        return json.load(f)


def create_delivery_map(solution_df, stps, farms, selected_date=None):
    """Create interactive map of deliveries."""
    fig = go.Figure()
    
    # Add STPs as red markers
    fig.add_trace(go.Scattermapbox(
        lat=stps['latitude'],
        lon=stps['longitude'],
        mode='markers',
        marker=dict(size=20, color='red', symbol='circle'),
        text=stps['stp_id'],
        name='STPs',
        hoverinfo='text'
    ))
    
    # Add farms as green markers
    fig.add_trace(go.Scattermapbox(
        lat=farms['latitude'],
        lon=farms['longitude'],
        mode='markers',
        marker=dict(size=8, color='green', opacity=0.6),
        text=farms['farm_id'],
        name='Farms',
        hoverinfo='text'
    ))
    
    # Add delivery routes if solution exists
    if solution_df is not None and len(solution_df) > 0:
        if selected_date:
            day_deliveries = solution_df[solution_df['date'] == selected_date]
        else:
            day_deliveries = solution_df.head(100)  # Show first 100 for performance
        
        # Create STP and farm location lookups
        stp_locs = dict(zip(stps['stp_id'], zip(stps['latitude'], stps['longitude'])))
        farm_locs = dict(zip(farms['farm_id'], zip(farms['latitude'], farms['longitude'])))
        
        for _, row in day_deliveries.iterrows():
            stp_loc = stp_locs.get(row['stp_id'])
            farm_loc = farm_locs.get(row['farm_id'])
            
            if stp_loc and farm_loc:
                fig.add_trace(go.Scattermapbox(
                    lat=[stp_loc[0], farm_loc[0]],
                    lon=[stp_loc[1], farm_loc[1]],
                    mode='lines',
                    line=dict(width=2, color='blue'),
                    opacity=0.5,
                    showlegend=False,
                    hoverinfo='skip'
                ))
    
    fig.update_layout(
        mapbox=dict(
            style='open-street-map',
            center=dict(lat=10.5, lon=76.2),
            zoom=7
        ),
        margin=dict(l=0, r=0, t=0, b=0),
        height=500,
        showlegend=True
    )
    
    return fig


def create_daily_delivery_chart(solution_df):
    """Create chart showing daily deliveries."""
    if solution_df is None or len(solution_df) == 0:
        return None
    
    daily_stats = solution_df.groupby('date').agg({
        'tons_delivered': 'sum',
        'farm_id': 'count'
    }).reset_index()
    daily_stats.columns = ['date', 'tons', 'deliveries']
    
    fig = make_subplots(specs=[[{"secondary_y": True}]])
    
    fig.add_trace(
        go.Bar(x=daily_stats['date'], y=daily_stats['tons'], 
               name='Tons Delivered', marker_color='#4CAF50'),
        secondary_y=False
    )
    
    fig.add_trace(
        go.Scatter(x=daily_stats['date'], y=daily_stats['deliveries'],
                   name='Number of Deliveries', line=dict(color='#FF9800', width=2)),
        secondary_y=True
    )
    
    fig.update_layout(
        title='Daily Delivery Volume',
        height=400,
        hovermode='x unified'
    )
    fig.update_yaxes(title_text="Tons Delivered", secondary_y=False)
    fig.update_yaxes(title_text="Deliveries", secondary_y=True)
    
    return fig


def create_stp_distribution_chart(solution_df):
    """Create pie chart of STP contribution."""
    if solution_df is None or len(solution_df) == 0:
        return None
    
    stp_stats = solution_df.groupby('stp_id')['tons_delivered'].sum().reset_index()
    
    fig = px.pie(
        stp_stats,
        values='tons_delivered',
        names='stp_id',
        title='Biosolid Distribution by STP',
        color_discrete_sequence=px.colors.qualitative.Set2
    )
    fig.update_layout(height=400)
    
    return fig


def create_carbon_breakdown_chart(config, summary):
    """Create carbon credit breakdown visualization."""
    if summary is None:
        return None
    
    # Use breakdown from summary if available
    if 'carbon_breakdown' in summary:
        breakdown = summary['carbon_breakdown']
        data = pd.DataFrame({
            'Category': ['Nitrogen Absorption', 'Soil Carbon', 'Transport Emissions', 'Leaching', 'Overflow'],
            'Value': [
                breakdown.get('synthetic_fertilizer_offset', 0),
                breakdown.get('soil_carbon_sequestration', 0),
                breakdown.get('transport_emissions', 0),
                breakdown.get('leaching_penalty', 0),
                breakdown.get('overflow_penalty', 0)
            ],
            'Type': ['Credit', 'Credit', 'Penalty', 'Penalty', 'Penalty']
        })
    else:
        # Fallback to estimate
        tons = summary.get('total_tons_delivered', 0)
        distance = summary.get('total_distance_traveled_km', 0)
        
        nitrogen_credit = tons * config['nitrogen_content_per_ton'] * config['carbon_credit_per_kg_nitrogen']
        biosolid_credit = tons * 1000 * config['carbon_credit_per_kg_biosolid']
        transport_penalty = distance * config['co2_emission_per_km']
        
        data = pd.DataFrame({
            'Category': ['Nitrogen Absorption', 'Soil Carbon', 'Transport Emissions'],
            'Value': [nitrogen_credit, biosolid_credit, -transport_penalty],
            'Type': ['Credit', 'Credit', 'Penalty']
        })
    
    fig = px.bar(
        data,
        x='Category',
        y='Value',
        color='Type',
        title='Carbon Credit Breakdown',
        color_discrete_map={'Credit': '#4CAF50', 'Penalty': '#F44336'}
    )
    fig.update_layout(height=400)
    
    return fig


def main():
    """Main dashboard application."""
    st.markdown('<h1 class="main-header">🌱 Kerala Bio-Circular Carbon Dashboard</h1>', 
                unsafe_allow_html=True)
    st.markdown('### Carbon-Aware Biosolid Logistics Optimization System')
    
    # Load data
    solution_df, summary = load_solution_data()
    
    try:
        stps, farms = load_location_data()
        config = load_config()
        data_loaded = True
    except Exception as e:
        data_loaded = False
        st.error(f"Please run the data generator and optimizer first: {e}")
    
    # Sidebar
    with st.sidebar:
        st.image("https://via.placeholder.com/150x50?text=Kerala+Carbon", width=200)
        st.markdown("---")
        st.header("📊 Control Panel")
        
        if solution_df is not None and len(solution_df) > 0:
            min_date = solution_df['date'].min()
            max_date = solution_df['date'].max()
            
            selected_date = st.date_input(
                "Select Date",
                value=min_date,
                min_value=min_date,
                max_value=max_date
            )
            
            show_routes = st.checkbox("Show Delivery Routes", value=True)
        
        st.markdown("---")
        st.markdown("**Status**")
        if summary:
            st.success("✅ Simulation Complete")
        else:
            st.warning("⚠️ Run optimizer first")
    
    # Main content
    if summary:
        # Key metrics row
        col1, col2, col3, col4 = st.columns(4)
        
        with col1:
            st.metric(
                "🚛 Total Deliveries",
                f"{summary['total_deliveries']:,}"
            )
        
        with col2:
            st.metric(
                "📦 Tons Delivered",
                f"{summary['total_tons_delivered']:,.0f}"
            )
        
        with col3:
            st.metric(
                "🌿 Carbon Credits",
                f"{summary['total_carbon_credits_kg_co2_eq']:,.0f}",
                delta="kg CO₂ eq"
            )
        
        with col4:
            st.metric(
                "🚗 Total Distance",
                f"{summary['total_distance_traveled_km']:,.0f}",
                delta="km"
            )
        
        st.markdown("---")
        
        # Map and charts
        col_left, col_right = st.columns([2, 1])
        
        with col_left:
            st.subheader("🗺️ Delivery Network Map")
            if data_loaded:
                map_fig = create_delivery_map(
                    solution_df, stps, farms,
                    pd.Timestamp(selected_date) if 'selected_date' in dir() else None
                )
                st.plotly_chart(map_fig, use_container_width=True)
        
        with col_right:
            st.subheader("📈 STP Distribution")
            if data_loaded:
                pie_fig = create_stp_distribution_chart(solution_df)
                if pie_fig:
                    st.plotly_chart(pie_fig, use_container_width=True)
        
        # Daily trends
        st.subheader("📊 Daily Delivery Trends")
        daily_fig = create_daily_delivery_chart(solution_df)
        if daily_fig:
            st.plotly_chart(daily_fig, use_container_width=True)
        
        # Carbon breakdown
        col1, col2 = st.columns(2)
        
        with col1:
            st.subheader("💚 Carbon Credit Analysis")
            if data_loaded:
                carbon_fig = create_carbon_breakdown_chart(config, summary)
                if carbon_fig:
                    st.plotly_chart(carbon_fig, use_container_width=True)
        
        with col2:
            st.subheader("📋 Summary Statistics")
            st.json(summary)
        
        # Data tables
        st.markdown("---")
        st.subheader("📝 Delivery Log")
        
        if solution_df is not None and len(solution_df) > 0:
            # Filter options
            col1, col2 = st.columns(2)
            with col1:
                stp_filter = st.multiselect(
                    "Filter by STP",
                    options=solution_df['stp_id'].unique(),
                    default=[]
                )
            with col2:
                show_n = st.slider("Show entries", 10, 500, 100)
            
            filtered_df = solution_df.copy()
            if stp_filter:
                filtered_df = filtered_df[filtered_df['stp_id'].isin(stp_filter)]
            
            st.dataframe(filtered_df.head(show_n), use_container_width=True)
            
            # Download button
            csv = solution_df.to_csv(index=False)
            st.download_button(
                label="📥 Download Full Solution CSV",
                data=csv,
                file_name="solution.csv",
                mime="text/csv"
            )
    
    else:
        st.info("👆 Run the optimizer to see results!")
        
        st.markdown("""
        ### Quick Start Guide
        
        1. **Generate Data**: Run `python src/data_generator.py` to create sample datasets
        2. **Run Optimizer**: Run `python src/optimizer.py` to generate the solution
        3. **View Dashboard**: Refresh this page to see results
        
        ```bash
        # From project root
        python src/data_generator.py
        python src/optimizer.py
        streamlit run src/dashboard.py
        ```
        """)
    
    # Footer
    st.markdown("---")
    st.markdown(
        "<p style='text-align: center; color: #666;'>"
        "🌱 Kerala Bio-Circular Carbon Challenge 2025 | "
        "Transforming Waste into Sustainable Agriculture"
        "</p>",
        unsafe_allow_html=True
    )


if __name__ == '__main__':
    main()
