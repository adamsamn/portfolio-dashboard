'''This script turns a Google Sheet into an interactive Streamlit dashboard for tracking my portfolio investments.
--Syncs with Google Sheets: Connects via API to pull the latest portfolio data and logs the daily total value into a "History" tab to track growth over time.
--Cleans the Data: Converts raw text and currency strings into math-ready numbers, filtering out any sold positions so you only see what you currently own.
--Categorizes Holdings: groups investments by Provider (e.g., T212, Vanguard), Asset Class (Stocks, fixed income, cash etc), and Tax Status (ISA vs. Non-ISA).
--Visualizations: total value, percentage returns, Annualised Equivalent Returns, and stock weights.'''

import pandas as pd
import numpy as np
from datetime import datetime
import streamlit as st
import plotly.express as px
import plotly.graph_objects as go
import gspread
from google.oauth2.service_account import Credentials

SCOPE = ["https://www.googleapis.com/auth/spreadsheets"]

# Credentials and sheet_id are loaded from .streamlit/secrets.toml — never
# hardcoded here so the project is safe to push to a public repo. See
# README.md for setup instructions.
_secrets = dict(st.secrets["gcp_service_account"])
sheet_id = _secrets.pop("sheet_id")
creds = Credentials.from_service_account_info(_secrets, scopes=SCOPE)
client = gspread.authorize(creds)

ws = client.open_by_key(sheet_id).sheet1
data = pd.DataFrame(ws.get_all_records())

data = data[data['Provider'].notna() & (data['Provider'] != '')]

# --- Data Cleaning and Type Conversion ---
# Special handling for 'Weight' column which contains '%'
data['Weight'] = data['Weight'].astype(str).str.rstrip('%')

# Convert all monetary and numeric columns to numeric types.
# Using errors='coerce' will turn any non-numeric values (like empty strings '') into NaN (Not a Number).
# This prevents the "Serialization of dataframe to Arrow table was unsuccessful" warning in Streamlit.
numeric_cols = ['Weight', 'P/L £', 'Current Value', 'Initial Cost', 'Price bought £', '# of Shares']
cols_to_convert = [col for col in numeric_cols if col in data.columns]
data[cols_to_convert] = data[cols_to_convert].apply(pd.to_numeric, errors='coerce')
data['Weight'] = data['Weight'] / 100

ISA_df = data[data['Date Sold'].isna() | (data['Date Sold'] == '')].groupby('Provider')[['Initial Cost','Current Value','P/L £','Weight']].sum()
ISA_df.replace('', pd.NA, inplace=True)
ISA_df.fillna(0, inplace=True)
ISA_df.loc['Total',:] = ISA_df.sum()
# Avoid division by zero by checking if 'Initial Cost' is zero
ISA_df['Return'] = np.where(ISA_df['Initial Cost'] != 0, 
                            (ISA_df['Current Value'] / ISA_df['Initial Cost']) - 1, 
                            0)  # Or np.nan if you'd prefer not to show 0

# Grouped byAsset class
Asset_class_df = data[data['Date Sold'].isna() | (data['Date Sold'] == '')].groupby('Asset Class')[['Initial Cost','Current Value','P/L £','Weight']].sum()
Asset_class_df.loc['Total',:] = Asset_class_df.sum()
Asset_class_df['Return'] = np.where(Asset_class_df['Initial Cost'] != 0, 
                            (Asset_class_df['Current Value'] / Asset_class_df['Initial Cost']) - 1, 0)  # Or np.nan if you'd prefer not to show 0

# Update History tab with total value
total_value = ISA_df.loc['Total','Current Value']

# Now open the "History" tab
history_ws = client.open_by_key(sheet_id).worksheet("History")

# Get all existing records in the "History" tab and today's date
history_data = pd.DataFrame(history_ws.get_all_records())
today_date = datetime.now().strftime('%Y-%m-%d')

# Check if there's already an entry for today's date
if today_date in history_data['Date'].values:
    # If the date exists, update the current value
    row_index = history_data[history_data['Date'] == today_date].index[0] + 2  #+2 because gspread index is 1-based, and there's a header
    history_ws.update_cell(row_index, 2, total_value)  # Update the 'Total Value' in column 2
else:
    # If today's date doesn't exist, check if the last recorded total value is the same
    if not history_data.empty and history_data.iloc[-1]['Total Value'] == total_value:
        print("Total Value has not changed; no new entry added.")
    else:
        # If no entry for today and Total Value is different, append a new row
        history_ws.append_row([today_date, total_value])

########## Streamlit App ############
st.set_page_config(page_title='Portfolio Monitor', page_icon=':bar_chart:',layout="wide")
st.title("Adam's Portfolio")
st.write(f"Total Portfolio Value: £{total_value:,.0f}")

# Define ISA status for each provider in ISA_df
isa_status_mapping = {
    'IE': 'Non-ISA',
    'II': 'Non-ISA',
    'Ll': 'Non-ISA',
    'Equiniti': 'Non-ISA',
    'M&G':'Non-ISA',
    'T212':'Non-ISA',
    'NS&I':'Non-ISA'
}

# Add an ISA Status column to ISA_df based on the mapping
ISA_df['ISA Status'] = ISA_df.index.map(lambda provider: isa_status_mapping.get(provider, 'ISA'))

# Exclude the 'Total' row before further processing
filtered_ISA_df = ISA_df[ISA_df.index != 'Total']

# Group by ISA Status and calculate the sum of Current Value
isa_status_df = filtered_ISA_df.groupby('ISA Status')['Current Value'].sum().reset_index()

# Create a pie chart for ISA Status
fig_isa_status = px.pie(
    isa_status_df,
    values='Current Value',
    names='ISA Status',
    title='Breakdown by ISA Status',
    color_discrete_sequence=px.colors.qualitative.Plotly
)
fig_isa_status.update_traces(
    textinfo='label+percent',
    showlegend=False,
    textfont=dict(color='white'),
    textposition='outside'
)

fig_isa_status.update_layout(
    title={
        'text': 'Breakdown by ISA Status',
        'x': 0.5,  # Center align title horizontally
        'xanchor': 'center',  # Anchor title at the center
        'yanchor': 'top'  # Position title at the top
    }
)

format_dict = {
    'Initial Cost': '£{:,.0f}',
    'Current Value': '£{:,.0f}',
    'P/L £': '£{:,.0f}',
    'Weight': '{:.1%}',
    'Return': '{:.1%}'
}

col1, col2 = st.columns(2)

with col1:
    # Pie chart for 'Asset Class'
    fig = px.pie(Asset_class_df[Asset_class_df.index != 'Total'].reset_index(), values='Current Value', names='Asset Class', 
             color_discrete_sequence=px.colors.qualitative.Plotly)
    fig.update_traces(textinfo='label+percent', showlegend=False, 
                  texttemplate='%{label}: %{percent:.1%}', textfont=dict(color='white'), textposition='outside')
    st.plotly_chart(fig, theme="streamlit", use_container_width=True)
    
    st.text('Asset class')
    st.dataframe(Asset_class_df.style.format(format_dict))

    # Time series line chart for 'Total Value'
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=history_data['Date'], y=history_data['Total Value'], mode='lines', name='Total Value'))

    min = (history_data['Total Value'].min()//1000) * 1000
    max = ((history_data['Total Value'].max()+999)//1000) * 1000
    fig.update_yaxes(range=[min, max])
    fig.update_layout(
        title={
            'text': 'Total Value Over Time',
            'x': 0.5, 'y': 0.86,
            'xanchor': 'center', 'yanchor': 'top',
            'font': {'size': 14, 'family': 'monospace'}
            },
        xaxis_title='',
        yaxis_title='',
        autosize=True
        )
    st.plotly_chart(fig, use_container_width=True, theme="streamlit")


with col2:
    # Add a pie chart for 'Asset Class' excluding cash
    non_cash_asset_classes = Asset_class_df[
        (Asset_class_df.index != 'Total') & (Asset_class_df.index != 'Cash')
    ]
    fig_non_cash = px.pie(
        non_cash_asset_classes.reset_index(),
        values='Current Value',
        names='Asset Class',
        title='Breakdown excluding Cash',
        color_discrete_sequence=px.colors.qualitative.Plotly
    )
    fig_non_cash.update_traces(
        textinfo='label+percent',
        showlegend=False,
        texttemplate='%{label}: %{percent:.1%}',
        textfont=dict(color='white'),
        textposition='outside'
    )
    #st.text("Breakdown by Asset Class ex Cash")
    st.plotly_chart(fig_non_cash, theme="streamlit", use_container_width=True)
        
    # Display the portfolio table
    st.text('Provider')
    st.dataframe(ISA_df.style.format(format_dict))    
    
    # Breakdown by ISA Status pie chart
    st.plotly_chart(fig_isa_status, theme="streamlit", use_container_width=True)

# Filter for active (unsold) equities only
equities_only = data[
    (data['Asset Class'] == 'Stocks') &
    (data['Date Sold'].isna() | (data['Date Sold'] == '')) &
    (data['Current Value'].notna())
].copy()

# Recalculate weight as a percentage of total equities' current value
total_equity_value = equities_only['Current Value'].sum()
equities_only['Equity Weight'] = equities_only['Current Value'] / total_equity_value

# Create a pie chart using recalculated equity weights
fig_equities_weight = px.pie(
    equities_only,
    values='Equity Weight',
    names='Company',  # Use 'Ticker' instead of 'Name' if you prefer
    title='Equities Only - Recalculated Weight Breakdown',
    color_discrete_sequence=px.colors.qualitative.Plotly
)

fig_equities_weight.update_traces(
    textinfo='label+percent',
    showlegend=False,
    texttemplate='%{label}: %{percent:.1%}',
    textfont=dict(color='white'),
    textposition='outside'
)

# Show Stocks only pie chart in Streamlit
st.plotly_chart(fig_equities_weight, theme="streamlit", use_container_width=True)


# Display the entire data DataFrame in Streamlit
st.subheader("Data DataFrame")
#st.dataframe(ISA_df.style.format(format_dict))

st.dataframe(data)

# Run with: streamlit run Googlesheets.py