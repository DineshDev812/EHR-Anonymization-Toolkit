import streamlit as st
import pandas as pd
import subprocess
import os
import glob
import time
import re
from datetime import datetime
import plotly.graph_objects as go


st.set_page_config(
    page_title="EHR Anonymization Toolkit",
    page_icon="🏥",
    layout="wide"
)


# ============================================================================
st.markdown("""
<style>
    .main-header {
        background: linear-gradient(135deg, #0a2a4a 0%, #1a5a8a 100%);
        padding: 2rem;
        border-radius: 20px;
        color: white;
        text-align: center;
        margin-bottom: 2rem;
    }
    .stat-card {
        background: linear-gradient(135deg, #1a5a8a 0%, #2a7ab0 100%);
        color: white;
        padding: 1.2rem;
        border-radius: 15px;
        text-align: center;
    }
    .stat-value {
        font-size: 2rem;
        font-weight: bold;
    }
    .success-box {
        background: #d4edda;
        color: #155724;
        padding: 1rem;
        border-radius: 10px;
        border-left: 4px solid #28a745;
        margin: 1rem 0;
    }
    .stButton > button {
        background: linear-gradient(135deg, #1a5a8a 0%, #2a7ab0 100%);
        color: white;
        border: none;
        padding: 0.5rem 2rem;
        border-radius: 25px;
        font-weight: bold;
        width: 100%;
    }
    [data-testid="stSidebar"] {
        background: linear-gradient(180deg, #0a2a4a 0%, #1a5a8a 100%);
    }
    [data-testid="stSidebar"] * {
        color: white;
    }
    .stats-table {
        width: 100%;
        border-collapse: collapse;
        background: white;
        border-radius: 12px;
        overflow: hidden;
        box-shadow: 0 2px 8px rgba(0,0,0,0.1);
        margin: 1rem 0;
    }
    .stats-table th {
        background: #1a5a8a;
        color: white;
        padding: 12px;
        text-align: center;
    }
    .stats-table td {
        padding: 10px;
        text-align: center;
        border-bottom: 1px solid #ddd;
    }
    .stats-table tr:hover td {
        background: #f0f4f8;
    }
    #MainMenu {visibility: hidden;}
    footer {visibility: hidden;}
</style>
""", unsafe_allow_html=True)

if 'logged_in' not in st.session_state:
    st.session_state.logged_in = False
if 'page' not in st.session_state:
    st.session_state.page = "login"
if 'last_stats' not in st.session_state:
    st.session_state.last_stats = None
if 'last_columns' not in st.session_state:
    st.session_state.last_columns = []


def parse_stats_from_output(output_text):
    """Parse statistics directly from pipeline console output"""
    stats = {}
    current_col = None
    
    lines = output_text.split('\n')
    
    for line in lines:
        line = line.strip()
        
        if line.isupper() and len(line) < 20 and not line.startswith('='):
            current_col = line
            stats[current_col] = {}
            continue
        
        if line.endswith(':') and line[:-1].isupper() and len(line) < 20:
            current_col = line[:-1]
            stats[current_col] = {}
            continue
        
        if current_col:
            if 'Mean:' in line:
                nums = re.findall(r'[\d.]+', line)
                if nums:
                    stats[current_col]['mean'] = float(nums[0])
            elif 'Std Dev:' in line or 'Std' in line:
                nums = re.findall(r'[\d.]+', line)
                if nums:
                    stats[current_col]['std dev'] = float(nums[0])
            elif 'Min:' in line:
                nums = re.findall(r'[\d.]+', line)
                if nums:
                    stats[current_col]['min'] = float(nums[0])
            elif 'Max:' in line:
                nums = re.findall(r'[\d.]+', line)
                if nums:
                    stats[current_col]['max'] = float(nums[0])
            elif 'Median:' in line:
                nums = re.findall(r'[\d.]+', line)
                if nums:
                    stats[current_col]['median'] = float(nums[0])
    
    return stats

# ============================================================================
# DISPLAY TABLE
# ============================================================================
def display_stats(stats):
    if not stats:
        return False
    
    rows = []
    for col, metrics in stats.items():
        rows.append({
            "Variable": col,
            "📈 Mean": f"{metrics.get('mean', 0):.2f}",
            "📊 Std Dev": f"{metrics.get('std dev', 0):.2f}",
            "📉 Min": f"{metrics.get('min', 0):.2f}",
            "📈 Max": f"{metrics.get('max', 0):.2f}",
            "📐 Median": f"{metrics.get('median', 0):.2f}"
        })
    
    if not rows:
        return False
    
    df = pd.DataFrame(rows)
    
    # HTML Table
    html = '<table class="stats-table">'
    html += '<thead><tr>'
    for col in df.columns:
        html += f'<th>{col}</th>'
    html += '</tr></thead><tbody>'
    
    for _, row in df.iterrows():
        html += '<tr>'
        for col in df.columns:
            if col == "Variable":
                html += f'<td style="font-weight: bold; color: #1a5a8a;">{row[col]}</td>'
            else:
                html += f'<td>{row[col]}</td>'
        html += '</tr>'
    
    html += '</tbody></table>'
    st.markdown(html, unsafe_allow_html=True)
    
    # Bar Chart
    fig = go.Figure(data=[
        go.Bar(
            x=df['Variable'].tolist(),
            y=[float(x) for x in df['📈 Mean'].tolist()],
            marker_color='#1a5a8a',
            text=[f'{float(x):.1f}' for x in df['📈 Mean'].tolist()],
            textposition='auto'
        )
    ])
    fig.update_layout(
        title="<b>Mean Values by Variable</b>",
        xaxis_title="Variable",
        yaxis_title="Mean Value",
        height=450,
        plot_bgcolor='white',
        paper_bgcolor='white',
        font=dict(color="#333")
    )
    fig.update_xaxes(gridcolor='#e0e0e0', showgrid=True)
    fig.update_yaxes(gridcolor='#e0e0e0', showgrid=True)
    st.plotly_chart(fig, use_container_width=True)
    
    return True

# ============================================================================
# LOGIN
# ============================================================================
def login_page():
    col1, col2, col3 = st.columns([1, 2, 1])
    with col2:
        st.markdown("""
        <div style="background: white; padding: 2rem; border-radius: 20px; 
                    box-shadow: 0 10px 30px rgba(0,0,0,0.2); margin-top: 3rem;">
            <div style="text-align: center;">
                <h1>🏥 EHR Privacy Toolkit</h1>
                <p>Secure Access for Researchers</p>
                <hr>
            </div>
        """, unsafe_allow_html=True)
        
        with st.form("login"):
            username = st.text_input("Username")
            password = st.text_input("Password", type="password")
            
            if st.form_submit_button("Login", use_container_width=True):
                if username == "researcher" and password == "researcher123":
                    st.session_state.logged_in = True
                    st.session_state.page = "dashboard"
                    st.rerun()
                else:
                    st.error("Invalid credentials. Use: researcher / 123")
        
        st.markdown("</div>", unsafe_allow_html=True)

# ============================================================================
# DASHBOARD
# ============================================================================
def dashboard_page():
    st.markdown("""
    <div class="main-header">
        <h1>🏥 EHR Privacy Toolkit</h1>
        <p>Privacy-Preserving Analysis for Medical Research</p>
        <p>🔒 Homomorphic Encryption | 🛡️ Differential Privacy | 📊 Synthetic Data</p>
    </div>
    """, unsafe_allow_html=True)
    
    col1, col2, col3, col4 = st.columns(4)
    
    synth_count = len(glob.glob("synthetic_*.csv"))
    encrypt_count = len(glob.glob("he_encrypted_*"))
    analysis_count = len(glob.glob("analysis_*.txt"))
    
    with col1:
        st.markdown(f'<div class="stat-card"><div class="stat-value">{synth_count}</div><div>Synthetic</div></div>', unsafe_allow_html=True)
    with col2:
        st.markdown(f'<div class="stat-card"><div class="stat-value">{encrypt_count}</div><div>Encrypted</div></div>', unsafe_allow_html=True)
    with col3:
        st.markdown(f'<div class="stat-card"><div class="stat-value">{analysis_count}</div><div>Analyses</div></div>', unsafe_allow_html=True)
    with col4:
        st.markdown(f'<div class="stat-card"><div class="stat-value">🔒</div><div>Private</div></div>', unsafe_allow_html=True)
    
    st.markdown("---")
    
    col1, col2, col3 = st.columns(3)
    with col1:
        if st.button("🆕 New Analysis"):
            st.session_state.page = "upload"
            st.rerun()
    with col2:
        if st.button("📊 View Results"):
            if st.session_state.last_stats:
                st.session_state.page = "results"
                st.rerun()
            else:
                st.warning("No results. Run analysis first!")
    with col3:
        if st.button("🔓 Decrypt"):
            st.session_state.page = "decrypt"
            st.rerun()
    
    st.markdown("---")
    
    # Show last analysis preview
    if st.session_state.last_stats:
        st.subheader("📋 Last Analysis Results")
        display_stats(st.session_state.last_stats)
    
    if st.button("🚪 Logout"):
        st.session_state.logged_in = False
        st.session_state.page = "login"
        st.rerun()

# ============================================================================
# UPLOAD PAGE
# ============================================================================
def upload_page():
    st.markdown('<div class="main-header"><h1>📤 Upload & Analyze</h1></div>', unsafe_allow_html=True)
    
    uploaded_file = st.file_uploader("Choose CSV file", type=['csv'])
    
    if uploaded_file:
        df = pd.read_csv(uploaded_file)
        st.success(f"✅ Loaded {len(df)} patients, {len(df.columns)} columns")
        
        with st.expander("Data Preview", expanded=True):
            st.dataframe(df.head(10))
        
        numeric_cols = df.select_dtypes(include=['number']).columns.tolist()
        
        if numeric_cols:
            col1, col2 = st.columns(2)
            with col1:
                selected_cols = st.multiselect("📊 Columns to encrypt:", numeric_cols, default=numeric_cols[:2])
            with col2:
                epsilon = st.slider("🛡️ Privacy Budget (ε)", 0.1, 5.0, 1.0, 0.1)
                if epsilon <= 0.5:
                    st.success("🔒 Maximum Privacy")
                elif epsilon <= 1.0:
                    st.success("🔐 High Privacy")
                elif epsilon <= 2.0:
                    st.warning("⚖️ Balanced")
                else:
                    st.info("📊 High Accuracy")
            
            temp_file = f"temp_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
            df.to_csv(temp_file, index=False)
            
            if st.button("🚀 RUN SECURE ANALYSIS", type="primary"):
                if selected_cols:
                    with st.spinner("🔐 Running privacy-preserving analysis..."):
                        # Run pipeline and capture output
                        cmd = f"python privacy_pipeline.py --input {temp_file} --encrypt {' '.join(selected_cols)} --epsilon {epsilon}"
                        result = subprocess.run(cmd, shell=True, capture_output=True, text=True)
                        
                        # Capture the full output
                        full_output = result.stdout + result.stderr
                        
                        # Parse statistics from output
                        stats = parse_stats_from_output(full_output)
                        
                        if stats:
                            st.session_state.last_stats = stats
                            st.session_state.last_columns = selected_cols
                            
                            st.markdown('<div class="success-box"><h3>✅ Analysis Complete!</h3><p>Statistics successfully extracted from your data.</p></div>', unsafe_allow_html=True)
                            
                            st.subheader("📊 Statistical Summary")
                            display_stats(stats)
                        else:
                            # If parsing fails, show raw output for debugging
                            st.warning("Could not parse statistics. Raw output below:")
                            st.code(full_output[:2000])
                        
                        # Also save to file for history
                        time.sleep(1)
                        analysis_files = glob.glob("analysis_*.txt")
                        if analysis_files:
                            latest = max(analysis_files, key=os.path.getctime)
                            with open(latest, 'r') as f:
                                file_content = f.read()
                            
                            with st.expander("📄 View Raw Analysis File"):
                                st.text(file_content)
                    
                    if os.path.exists(temp_file):
                        os.remove(temp_file)
                else:
                    st.warning("Please select at least one column to encrypt.")
    
    if st.button("← Back to Dashboard"):
        st.session_state.page = "dashboard"
        st.rerun()

def results_page():
    st.markdown('<div class="main-header"><h1>📊 Analysis Results</h1></div>', unsafe_allow_html=True)
    
    if st.session_state.last_stats:
        st.subheader("📈 Statistical Summary")
        st.markdown("**Mean, Standard Deviation, Minimum, Maximum, and Median values:**")
        display_stats(st.session_state.last_stats)
        
        # Show when it was analyzed
        st.caption(f"Analysis performed: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    else:
        st.info("No analysis results found. Please run an analysis first.")
    
    if st.button("← Back to Dashboard"):
        st.session_state.page = "dashboard"
        st.rerun()

# ============================================================================
# DECRYPT PAGE
# ============================================================================
def decrypt_page():
    st.markdown('<div class="main-header"><h1>🔓 Decrypt Patient Data</h1></div>', unsafe_allow_html=True)
    
    st.warning("⚠️ Decrypting reveals individual patient data. Authorized use only.")
    
    encrypted_dirs = glob.glob("he_encrypted_*")
    context_files = glob.glob("he_context_*.full")
    
    if encrypted_dirs and context_files:
        col1, col2 = st.columns(2)
        with col1:
            selected_dir = st.selectbox("📁 Dataset:", encrypted_dirs)
        with col2:
            selected_ctx = st.selectbox("🔑 Context:", context_files)
        
        patient_files = glob.glob(f"{selected_dir}/*.he")
        if patient_files:
            patient = st.selectbox("👤 Patient:", [os.path.basename(f).replace('.he', '') for f in patient_files[:50]])
            
            if st.button("🔓 Decrypt Patient", type="primary"):
                with st.spinner("Decrypting..."):
                    cmd = f"python researcher_tool.py --context {selected_ctx} --decrypt {selected_dir}/{patient}.he"
                    result = subprocess.run(cmd, shell=True, capture_output=True, text=True)
                    st.code(result.stdout)
                    st.info(f"📝 Decryption logged: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        else:
            st.warning("No patient files found.")
    else:
        st.info("No encrypted data found. Run an analysis first!")
    
    if st.button("← Back to Dashboard"):
        st.session_state.page = "dashboard"
        st.rerun()

def main():
    if st.session_state.page == "login":
        login_page()
    elif st.session_state.page == "dashboard":
        dashboard_page()
    elif st.session_state.page == "upload":
        upload_page()
    elif st.session_state.page == "results":
        results_page()
    elif st.session_state.page == "decrypt":
        decrypt_page()
    else:
        dashboard_page()

if __name__ == "__main__":
    main()