# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                              IMPORTS & DEPENDENCIES                          ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

from flask import Flask, render_template, jsonify, request, Response
import requests
import uuid
import random
import json
from io import StringIO
import pandas as pd
import time
from utils.fetch_logs import get_s3_logs_as_df, clear_s3_bucket
from plotly_figures.charts import (
    create_distribution_pie, create_energy_bar, create_timeline_line,
    create_latency_boxplot, create_latency_histogram, 
    create_cumulative_energy_chart, create_arrival_heatmap
)

# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                           APPLICATION CONFIGURATION                          ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

API_GATEWAY_URL = "https://yt2gvy0y5b.execute-api.eu-west-1.amazonaws.com/default/edgeLambda"
app = Flask(__name__)

# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                           GLOBAL VARIABLES & STORAGE                        ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

# This will now just hold latency data for the current session
session_latency_data = {}

# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                              DASHBOARD ROUTES                               ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

@app.route('/')
def simulation():
    """
    Renders the Simulation Control tab.
    
    This route serves as the primary interface for the H9FEC IoT simulator,
    providing controls for starting new simulations and managing IoT device
    task generation processes.
    
    Returns:
        Rendered simulation.html template for IoT task simulation control
    """
    return render_template('simulation.html')

@app.route('/analytics')
def analytics():
    """
    Renders the Analytics & EDA (Exploratory Data Analysis) tab.
    
    This route provides comprehensive data analytics and visualization
    capabilities for the H9FEC system, including:
    - Real-time processing location distribution
    - Energy consumption analysis
    - Task completion timeline visualization
    - Latency performance metrics
    
    Returns:
        Rendered analytics.html template with embedded charts and metrics
    """
    df = get_s3_logs_as_df()
    charts = {}
    if not df.empty:
        # Merge S3 logs with locally stored latency data for a complete dataset
        latency_df = pd.DataFrame.from_dict(session_latency_data, orient='index', columns=['latency']).reset_index().rename(columns={'index': 'segment_id'})
        if not latency_df.empty:
            df = pd.merge(df, latency_df, on='segment_id', how='left')
        
        charts = {
            'pie': create_distribution_pie(df),
            'bar': create_energy_bar(df),
            'line': create_timeline_line(df),
            'box': create_latency_boxplot(df)
        }
    return render_template('analytics.html', charts=charts)

# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                           IOT TASK SIMULATION ROUTES                        ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

@app.route('/start_simulation', methods=['POST'])
def start_simulation():
    """
    Clears previous session data from S3 and runs a new simulation.
    
    This function represents the core IoT device simulation functionality:
    1. Clears previous simulation data from S3 bucket
    2. Generates multiple computational tasks with unique identifiers
    3. Segments each task into smaller processing units
    4. Sends segments to the Edge Lambda function via API Gateway
    5. Tracks task status and performance metrics
    6. Handles edge/cloud processing decisions
    
    Returns:
        JSON response with detailed results of all processed task segments
    """
    try:
        clear_s3_bucket()
        session_latency_data.clear()
    except Exception as e:
        return jsonify({"error": f"Failed to clear S3 bucket: {str(e)}"}), 500

    num_tasks_to_send = (request.json or {}).get('num_tasks', 1)
    results = []

    for _ in range(num_tasks_to_send):
        task_id = f"task_{uuid.uuid4().hex[:6]}"
        num_segments = random.randint(2, 3)
        
        for i in range(num_segments):
            segment_id = f"{task_id}_seg{i+1}"
            payload = { "segment_id": segment_id, "complexity": random.randint(100, 1000) }
            
            try:
                start_time = time.time()
                response = requests.post(API_GATEWAY_URL, json=payload, timeout=15)
                latency = (time.time() - start_time) * 1000
                response.raise_for_status()
                
                result_data = response.json()
                session_latency_data[segment_id] = latency # Store latency for this session
                
                # ┌─────────────────────────────────────────────────────────────────┐
                # │                    Ensure required fields are present           │
                # └─────────────────────────────────────────────────────────────────┘
                # Always include segment_id from our request
                result_data['segment_id'] = segment_id
                result_data['latency'] = latency
                result_data['status'] = 'Success'
                
                # Extract location from nested decision object if it exists
                if 'decision' in result_data and isinstance(result_data['decision'], dict):
                    result_data['location'] = result_data['decision'].get('location', 'Unknown')
                elif 'location' not in result_data:
                    result_data['location'] = 'Unknown'
                
                results.append(result_data)
            except requests.exceptions.RequestException as e:
                results.append({
                    'segment_id': segment_id, 
                    'status': 'Error', 
                    'location': f'Error: {str(e)}',
                    'latency': 0
                })

    return jsonify(results)

# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                           DATA EXPORT & REPORTING ROUTES                    ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

@app.route('/download_csv')
def download_csv():
    """
    Generates a comprehensive CSV from the current session's S3 logs.
    
    This route provides data export functionality for the H9FEC system,
    allowing users to download comprehensive logs of task processing,
    edge/cloud decisions, energy consumption, and performance metrics
    in CSV format for external analysis.
    
    Returns:
        CSV file download response or 404 if no data available
    """
    df = get_s3_logs_as_df()
    if df.empty:
        return "No log data available to download.", 404
    
    # ┌─────────────────────────────────────────────────────────────────────────┐
    # │                    Merge with latency data for full report              │
    # └─────────────────────────────────────────────────────────────────────────┘
    latency_df = pd.DataFrame.from_dict(session_latency_data, orient='index', columns=['latency']).reset_index().rename(columns={'index': 'segment_id'})
    if not latency_df.empty:
        df = pd.merge(df, latency_df, on='segment_id', how='left')

    csv_buffer = StringIO()
    df.to_csv(csv_buffer, index=False)
    
    return Response(
        csv_buffer.getvalue(),
        mimetype="text/csv",
        headers={"Content-disposition": "attachment; filename=iot_offloading_session_logs.csv"}
    )

@app.route('/report')
def report():
    """
    Generates a comprehensive HTML report with metrics and advanced charts.
    
    This route creates detailed analytical reports for the H9FEC system
    performance, including:
    - Key performance indicators (KPIs)
    - Edge vs Cloud processing distribution
    - Energy consumption analysis
    - Latency performance metrics
    - Advanced visualization charts
    
    Returns:
        HTML report template with embedded charts and metrics
    """
    df = get_s3_logs_as_df()
    if df.empty:
        return render_template('report.html', metrics=None, charts=None)

    # ┌─────────────────────────────────────────────────────────────────────────┐
    # │                    Merge S3 logs with latency data                      │
    # └─────────────────────────────────────────────────────────────────────────┘
    latency_df = pd.DataFrame.from_dict(session_latency_data, orient='index', columns=['latency']).reset_index().rename(columns={'index': 'segment_id'})
    if not latency_df.empty:
        df = pd.merge(df, latency_df, on='segment_id', how='left')
    
    # ┌─────────────────────────────────────────────────────────────────────────┐
    # │                        Calculate Key Metrics                            │
    # └─────────────────────────────────────────────────────────────────────────┘
    total_segments = len(df)
    edge_count = df[df['location'] == 'Edge'].shape[0]
    cloud_count = df[df['location'] == 'Cloud'].shape[0]
    avg_latency = df['latency'].mean() if 'latency' in df.columns and not df['latency'].empty else 0
    avg_energy = df['energy_consumed'].mean() if 'energy_consumed' in df.columns and not df['energy_consumed'].empty else 0
    
    metrics = {
        "total_segments": total_segments,
        "edge_percentage": (edge_count / total_segments) * 100 if total_segments > 0 else 0,
        "cloud_percentage": (cloud_count / total_segments) * 100 if total_segments > 0 else 0,
        "avg_latency": f"{avg_latency:.2f} ms",
        "avg_energy": f"{avg_energy:.2f} units"
    }

    # ┌─────────────────────────────────────────────────────────────────────────┐
    # │                    Generate Advanced Charts for Report                  │
    # └─────────────────────────────────────────────────────────────────────────┘
    report_charts = {
        'latency_hist': create_latency_histogram(df, light_theme=True),
        'cumulative_energy': create_cumulative_energy_chart(df, light_theme=True),
        'arrival_heatmap': create_arrival_heatmap(df, light_theme=True)
    }

    return render_template('report.html', metrics=metrics, charts=report_charts)

# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                           APPLICATION ENTRY POINT                           ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

if __name__ == '__main__':
    """
    Main entry point for the H9FEC Flask IoT Simulator Application.
    
    Starts the Flask development server with debug mode enabled for
    development and testing purposes. In production, this should be
    deployed using a proper WSGI server like Gunicorn or uWSGI.
    """
    app.run(debug=True)
