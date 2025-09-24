// src/components/LikelihoodDisplay.jsx
import React from 'react';

const LikelihoodDisplay = ({ likelihood }) => {
  if (!likelihood) return null;

  const getLikelihoodColor = (text) => {
    switch (text) {
      case "Near Guarantee":
        return "text-green-400";
      case "Likely":
        return "text-green-500";
      case "Possible":
        return "text-yellow-400";
      case "Unlikely":
        return "text-red-500";
      default:
        return "text-gray-400";
    }
  };

  return (
    <div className="text-center mb-6">
      <h3 className="text-sm text-gray-400 uppercase tracking-wider">Likelihood to Hit</h3>
      <p className={`text-3xl font-bold ${getLikelihoodColor(likelihood.text)}`}>{likelihood.text}</p>
      <p className="text-lg text-gray-400">{likelihood.percentage}%</p>
    </div>
  );
};

export default LikelihoodDisplay;