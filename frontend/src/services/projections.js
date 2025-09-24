// src/services/projections.js
import { getRequest, postRequest } from './api';

// Fetch player projections for a given sport
export const fetchPlayerProjections = async (sport, playerId, token = null) => {
  try {
    const endpoint = `/projections/${sport}/player/${playerId}`;
    const data = await getRequest(endpoint, token);
    return data; // Expected: { projections: [...] }
  } catch (error) {
    console.error('Error fetching player projections:', error.message);
    throw error;
  }
};

// Fetch team projections for a given sport
export const fetchTeamProjections = async (sport, teamId, token = null) => {
  try {
    const endpoint = `/projections/${sport}/team/${teamId}`;
    const data = await getRequest(endpoint, token);
    return data; // Expected: { projections: [...] }
  } catch (error) {
    console.error('Error fetching team projections:', error.message);
    throw error;
  }
};

// Submit a new bet for tracking
export const submitBet = async (betData, token) => {
  try {
    const endpoint = '/bets';
    const data = await postRequest(endpoint, betData, token);
    return data; // Expected: confirmation or saved bet object
  } catch (error) {
    console.error('Error submitting bet:', error.message);
    throw error;
  }
};
