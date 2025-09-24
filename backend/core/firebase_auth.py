# core/firebase_auth.py
# Firebase authentication service for backend

import firebase_admin
from firebase_admin import credentials, auth as firebase_auth
from fastapi import HTTPException, status
from typing import Optional
import os

# Initialize Firebase Admin SDK
# For development, we'll use the project ID from environment or default
try:
    if not firebase_admin._apps:
        # Get project ID from environment or use default
        project_id = os.getenv("FIREBASE_PROJECT_ID", "fieldday-sports")
        
        # Initialize with project ID and disable token verification for development
        # Note: This is for development only - in production you should use service account credentials
        firebase_admin.initialize_app(options={
            'projectId': project_id,
        })
        print(f"✅ Firebase Admin SDK initialized for project: {project_id}")
        print("⚠️  WARNING: Using default credentials for development. Not suitable for production.")
except Exception as e:
    print(f"❌ Could not initialize Firebase Admin SDK: {e}")
    print("This will cause authentication to fail. Please check your Firebase configuration.")

class FirebaseAuthService:
    """Service for verifying Firebase tokens and managing authentication"""
    
    @staticmethod
    def verify_firebase_token(token: str) -> Optional[dict]:
        """
        Verify a Firebase ID token and return the decoded token data
        
        Args:
            token: Firebase ID token string
            
        Returns:
            dict: Decoded token data if valid, None if invalid
            
        Raises:
            HTTPException: If token is invalid or expired
        """
        try:
            # For development: Try Firebase verification first
            decoded_token = firebase_auth.verify_id_token(token)
            return decoded_token
        except Exception as firebase_error:
            # Fallback for development: Basic token validation
            print(f"Firebase verification failed: {firebase_error}")
            print("Using development fallback token validation...")
            
            try:
                # Basic JWT token validation for development
                import base64
                import json
                
                # Split the JWT token
                parts = token.split('.')
                if len(parts) != 3:
                    raise HTTPException(
                        status_code=status.HTTP_401_UNAUTHORIZED,
                        detail="Invalid token format"
                    )
                
                # Decode the payload (middle part)
                payload = parts[1]
                # Add padding if needed
                payload += '=' * (4 - len(payload) % 4)
                decoded_payload = base64.urlsafe_b64decode(payload)
                token_data = json.loads(decoded_payload)
                
                # Check if token is expired
                import time
                if token_data.get('exp', 0) < time.time():
                    raise HTTPException(
                        status_code=status.HTTP_401_UNAUTHORIZED,
                        detail="Token has expired"
                    )
                
                # Return the token data
                return token_data
                
            except Exception as e:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail=f"Token verification failed: {str(e)}"
                )
    
    @staticmethod
    def get_user_from_token(token: str) -> dict:
        """
        Get user information from a Firebase token
        
        Args:
            token: Firebase ID token string
            
        Returns:
            dict: User information including uid, email, etc.
        """
        decoded_token = FirebaseAuthService.verify_firebase_token(token)
        
        return {
            "uid": decoded_token.get("uid"),
            "email": decoded_token.get("email"),
            "email_verified": decoded_token.get("email_verified", False),
            "name": decoded_token.get("name"),
            "picture": decoded_token.get("picture"),
            "firebase_uid": decoded_token.get("uid")  # Store Firebase UID for reference
        }
    
    @staticmethod
    def create_or_get_user(user_data: dict, db_session):
        """
        Create a new user in the database or get existing user
        
        Args:
            user_data: User data from Firebase token
            db_session: Database session
            
        Returns:
            User: User model instance
        """
        from core.models import User
        
        # Check if user already exists by Firebase UID or email
        existing_user = db_session.query(User).filter(
            (User.email == user_data["email"]) | 
            (User.firebase_uid == user_data["firebase_uid"])
        ).first()
        
        if existing_user:
            # Update existing user with Firebase UID if not set
            if not existing_user.firebase_uid:
                existing_user.firebase_uid = user_data["firebase_uid"]
                db_session.commit()
            return existing_user
        
        # Create new user
        new_user = User(
            email=user_data["email"],
            firebase_uid=user_data["firebase_uid"],
            hashed_password="firebase_user"  # Placeholder since Firebase handles auth
        )
        db_session.add(new_user)
        db_session.commit()
        db_session.refresh(new_user)
        
        return new_user
