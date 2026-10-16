// src/services/auth.js
import {
  signInWithEmailAndPassword,
  createUserWithEmailAndPassword,
  signOut,
  onIdTokenChanged,
  GoogleAuthProvider,
  signInWithPopup,
  deleteUser
} from 'firebase/auth';
import { auth } from '../config/firebase.js';

// Email/Password Authentication
export const login = async (email, password) => {
  try {
    const userCredential = await signInWithEmailAndPassword(auth, email, password);
    const user = userCredential.user;
    const token = await user.getIdToken();
    
    return {
      token,
      user: {
        uid: user.uid,
        email: user.email,
        displayName: user.displayName,
        emailVerified: user.emailVerified
      }
    };
  } catch (error) {
    // Keep the raw error in the console - the mapped message is for humans,
    // this is what you actually debug config problems with.
    console.error('[auth]', error.code, error.message, error);
    throw new Error(getFirebaseErrorMessage(error.code));
  }
};

export const register = async (email, password) => {
  try {
    const userCredential = await createUserWithEmailAndPassword(auth, email, password);
    const user = userCredential.user;
    const token = await user.getIdToken();
    
    return {
      token,
      user: {
        uid: user.uid,
        email: user.email,
        displayName: user.displayName,
        emailVerified: user.emailVerified
      }
    };
  } catch (error) {
    // Keep the raw error in the console - the mapped message is for humans,
    // this is what you actually debug config problems with.
    console.error('[auth]', error.code, error.message, error);
    throw new Error(getFirebaseErrorMessage(error.code));
  }
};

// Google Sign-In
export const signInWithGoogle = async () => {
  try {
    const provider = new GoogleAuthProvider();
    const result = await signInWithPopup(auth, provider);
    const user = result.user;
    const token = await user.getIdToken();
    
    return {
      token,
      user: {
        uid: user.uid,
        email: user.email,
        displayName: user.displayName,
        emailVerified: user.emailVerified
      }
    };
  } catch (error) {
    // Keep the raw error in the console - the mapped message is for humans,
    // this is what you actually debug config problems with.
    console.error('[auth]', error.code, error.message, error);
    throw new Error(getFirebaseErrorMessage(error.code));
  }
};

// Logout
export const logout = async () => {
  try {
    await signOut(auth);
  } catch (error) {
    // Keep the raw error in the console - the mapped message is for humans,
    // this is what you actually debug config problems with.
    console.error('[auth]', error.code, error.message, error);
    throw new Error(getFirebaseErrorMessage(error.code));
  }
};

// Auth state listener
// Uses onIdTokenChanged (not onAuthStateChanged) so this also fires when
// Firebase silently refreshes the ID token in the background (tokens expire
// hourly). onAuthStateChanged only fires on sign-in/sign-out, which meant
// the token cached in React state/localStorage would go stale after an
// hour and the backend would start rejecting it with 401s.
export const onAuthStateChange = (callback) => {
  return onIdTokenChanged(auth, async (user) => {
    if (user) {
      const token = await user.getIdToken();
      callback({
        token,
        user: {
          uid: user.uid,
          email: user.email,
          displayName: user.displayName,
          emailVerified: user.emailVerified
        }
      });
    } else {
      callback(null);
    }
  });
};

// Helper function to convert Firebase error codes to user-friendly messages.
//
// Unrecognised codes previously collapsed to a generic "Authentication failed",
// which hid exactly the errors you hit when deploying for the first time -
// unauthorised domain, bad API key, provider not enabled. Those now get
// explicit messages, and anything still unknown surfaces its raw code instead
// of being swallowed.
const getFirebaseErrorMessage = (errorCode) => {
  switch (errorCode) {
    // --- Deployment/config errors (not user mistakes) ---
    case 'auth/unauthorized-domain':
      return 'This domain is not authorised in Firebase. Add it under Authentication → Settings → Authorised domains.';
    case 'auth/invalid-api-key':
    case 'auth/api-key-not-valid':
    case 'auth/api-key-not-valid.-please-pass-a-valid-api-key.':
      return 'Invalid Firebase API key — the VITE_FIREBASE_* build args may be missing or wrong.';
    case 'auth/configuration-not-found':
      return 'Firebase config not found. Is the Email/Password provider enabled for this project?';
    case 'auth/operation-not-allowed':
      return 'This sign-in method is disabled in the Firebase console.';
    case 'auth/invalid-credential':
      return 'Incorrect email or password.';
    case 'auth/user-not-found':
      return 'No account found with this email address.';
    case 'auth/wrong-password':
      return 'Incorrect password.';
    case 'auth/email-already-in-use':
      return 'An account with this email already exists.';
    case 'auth/weak-password':
      return 'Password should be at least 6 characters.';
    case 'auth/invalid-email':
      return 'Invalid email address.';
    case 'auth/user-disabled':
      return 'This account has been disabled.';
    case 'auth/too-many-requests':
      return 'Too many failed attempts. Please try again later.';
    case 'auth/network-request-failed':
      return 'Network error. Please check your connection.';
    case 'auth/popup-closed-by-user':
      return 'Sign-in popup was closed. Please try again.';
    case 'auth/popup-blocked':
      return 'Your browser blocked the sign-in popup. Allow popups and retry.';
    default:
      // Surface the raw code rather than hiding it - an unrecognised code is
      // almost always a configuration problem, and the code is the only thing
      // that identifies which one.
      return `Authentication failed (${errorCode || 'unknown error'}).`;
  }
};

// Remove the Firebase sign-in record of the signed-in user (account deletion,
// after the server has deleted the data). Firebase refuses this when the
// sign-in is old; the caller handles 'requires-recent-login'.
export const deleteSignIn = async () => {
  if (!auth.currentUser) return { ok: true };
  try {
    await deleteUser(auth.currentUser);
    return { ok: true };
  } catch (error) {
    console.error('[auth]', error.code, error.message);
    return { ok: false, recentLoginNeeded: error.code === 'auth/requires-recent-login' };
  }
};
