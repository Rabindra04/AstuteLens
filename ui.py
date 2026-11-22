"""Small shared UI helpers."""
import streamlit as st
def show_loading(placeholder, text):
    """Draw the bouncing-dots loading pill into a placeholder."""
    placeholder.markdown(
        f'<div class="thinking"><span class="dots">'
        f'<i></i><i></i><i></i></span>'
        f'<span class="shimmer">{text}</span></div>',
        unsafe_allow_html=True
    )
def queue_question(text):
    """Button callback: hand an example question to the chat flow."""
    st.session_state.pending_question = text