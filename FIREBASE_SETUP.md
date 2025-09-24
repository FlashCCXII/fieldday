# Firebase Authentication Setup Guide

## Overview
Your Field Day Sports app now uses Firebase Authentication instead of the previous custom JWT system. This provides better security, user experience, and includes features like Google Sign-In.

## What's Changed

### Frontend Changes
- ✅ Firebase SDK installed
- ✅ New authentication service using Firebase Auth
- ✅ Updated AuthModal with Google Sign-In button
- ✅ Updated useAuth hook for Firebase integration
- ✅ Updated Navbar and Sidebar components
- ✅ Environment variable configuration

### Backend Changes
- ✅ Firebase Admin SDK installed
- ✅ New Firebase authentication service
- ✅ Updated User model to support Firebase UID
- ✅ Removed old JWT authentication system
- ✅ Updated API endpoints to verify Firebase tokens

## Setup Instructions

### 1. Create Firebase Project

1. Go to [Firebase Console](https://console.firebase.google.com/)
2. Click "Create a project" or "Add project"
3. Name your project (e.g., "fieldday-sports")
4. Enable Google Analytics (optional)
5. Click "Create project"

### 2. Enable Authentication

1. In your Firebase project, go to "Authentication" in the left sidebar
2. Click "Get started"
3. Go to "Sign-in method" tab
4. Enable the following providers:
   - **Email/Password**: Click "Email/Password" → Enable → Save
   - **Google**: Click "Google" → Enable → Add your project support email → Save

### 3. Get Firebase Configuration

1. Go to Project Settings (gear icon) → General tab
2. Scroll down to "Your apps" section
3. Click "Add app" → Web app (</> icon)
4. Register your app with nickname "fieldday-frontend"
5. Copy the Firebase configuration object

### 4. Configure Frontend

1. Copy `.env.example` to `.env` in the frontend directory:
   ```bash
   cd frontend
   cp .env.example .env
   ```

2. Update `.env` with your Firebase configuration:
   ```env
   VITE_FIREBASE_API_KEY=your-actual-api-key
   VITE_FIREBASE_AUTH_DOMAIN=your-project.firebaseapp.com
   VITE_FIREBASE_PROJECT_ID=your-actual-project-id
   VITE_FIREBASE_STORAGE_BUCKET=your-project.appspot.com
   VITE_FIREBASE_MESSAGING_SENDER_ID=your-actual-sender-id
   VITE_FIREBASE_APP_ID=your-actual-app-id
   ```

### 5. Configure Backend (Optional for Development)

For development, Firebase Admin SDK will use default credentials. For production:

1. Go to Firebase Console → Project Settings → Service accounts
2. Click "Generate new private key"
3. Download the JSON file
4. Set environment variable:
   ```bash
   export GOOGLE_APPLICATION_CREDENTIALS="path/to/your/service-account-key.json"
   ```

### 6. Update Database Schema

The User model now includes a `firebase_uid` field. You'll need to update your database:

```sql
ALTER TABLE users ADD COLUMN firebase_uid VARCHAR(255) UNIQUE;
ALTER TABLE users ALTER COLUMN hashed_password DROP NOT NULL;
```

### 7. Test the Setup

1. Start the backend:
   ```bash
   cd backend
   /opt/anaconda3/envs/nfl/bin/python -m uvicorn main:app --reload
   ```

2. Start the frontend:
   ```bash
   cd frontend
   npm run dev
   ```

3. Test authentication:
   - Click "Sign In" in the navbar
   - Try email/password signup
   - Try Google Sign-In
   - Check that user data is stored in your database

## Features

### ✅ What Works Now
- **Email/Password Authentication**: Users can sign up and sign in with email/password
- **Google Sign-In**: One-click authentication with Google accounts
- **Automatic Token Management**: Firebase handles token refresh automatically
- **User State Persistence**: Users stay logged in across browser sessions
- **Secure Backend Verification**: Backend verifies Firebase tokens for API access

### 🔧 User Experience Improvements
- **Better Error Messages**: Clear, user-friendly error messages
- **Loading States**: Visual feedback during authentication
- **Social Login**: Easy sign-in with Google
- **Automatic Logout**: Handles token expiration gracefully

## Troubleshooting

### Common Issues

1. **"Firebase not initialized" error**
   - Check that your `.env` file has correct Firebase configuration
   - Restart the development server after updating `.env`

2. **"Invalid Firebase token" error**
   - Make sure Firebase Admin SDK is properly configured
   - Check that the backend is using the correct Firebase project

3. **Google Sign-In not working**
   - Verify Google Sign-In is enabled in Firebase Console
   - Check that your domain is authorized in Firebase Console

4. **Database errors**
   - Make sure you've updated the database schema
   - Check that the `firebase_uid` column exists

### Getting Help

If you encounter issues:
1. Check the browser console for error messages
2. Check the backend logs for authentication errors
3. Verify your Firebase configuration matches your project settings
4. Ensure all environment variables are set correctly

## Security Notes

- Firebase handles all password hashing and token generation
- Tokens are automatically refreshed by Firebase
- Backend verifies tokens with Firebase servers
- No sensitive authentication data is stored in your database
- Google Sign-In provides additional security through OAuth2

## Next Steps

Once Firebase is set up, you can:
1. Add more authentication providers (Facebook, Twitter, etc.)
2. Implement email verification
3. Add password reset functionality
4. Set up user roles and permissions
5. Add social login with other providers
