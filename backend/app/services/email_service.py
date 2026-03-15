"""
Email Service
Handles booking confirmation emails
"""
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import os
from datetime import datetime


def send_booking_confirmation_email(user_name, user_email, booking_request, confirmation):
    """
    Send booking confirmation email to user
    
    Args:
        user_name: User's name
        user_email: User's email address
        booking_request: Dictionary with booking details
        confirmation: Confirmation details from booking automation
    
    Returns:
        Boolean indicating success
    """
    try:
        # Get email configuration
        smtp_server = os.getenv('SMTP_SERVER', 'smtp.gmail.com')
        smtp_port = int(os.getenv('SMTP_PORT', 587))
        sender_email = os.getenv('SENDER_EMAIL')
        sender_password = os.getenv('SENDER_PASSWORD')
        
        if not all([sender_email, sender_password]):
            print("Email credentials not configured")
            return False
        
        # Create email content
        subject = f"Booking Confirmation - {booking_request.get('restaurant_name', 'Restaurant')}"
        
        conf_num = confirmation.get('confirmation_number', 'Confirmed by phone') if confirmation else 'Confirmed by phone'
        
        body = f"""
Hello {user_name},

Your restaurant booking has been confirmed!

Restaurant: {booking_request.get('restaurant_name', 'N/A')}
Date: {booking_request.get('date', 'N/A')}
Time: {booking_request.get('time', 'N/A')}
Party Size: {booking_request.get('party_size', 'N/A')} guests

Confirmation Number: {conf_num}

Special Requests: {booking_request.get('special_requests', 'None')}

This booking was made via Amazon Nova Restaurant Booking Assistant.
Please arrive 10-15 minutes early.

Thank you!
Amazon Nova Booking Team
"""
        
        # Send email
        message = MIMEMultipart()
        message["From"] = sender_email
        message["To"] = user_email
        message["Subject"] = subject
        message.attach(MIMEText(body, "plain"))
        
        # Connect to SMTP server
        server = smtplib.SMTP(smtp_server, smtp_port)
        server.starttls()
        server.login(sender_email, sender_password)
        
        # Send email
        server.send_message(message)
        server.quit()
        
        print(f"Confirmation email sent to {user_email}")
        return True
    
    except smtplib.SMTPAuthenticationError:
        print("Email authentication failed. Check credentials in .env")
        return False
    except Exception as e:
        print(f"Email Send Error: {e}")
        return False
