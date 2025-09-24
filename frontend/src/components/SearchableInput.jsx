// src/components/SearchableInput.jsx
import React, { useState, useEffect, useRef } from "react";

const SearchableInput = ({ label, options, onSelect, disabled, value }) => {
  const [inputValue, setInputValue] = useState('');
  const [isOpen, setIsOpen] = useState(false);
  const wrapperRef = useRef(null);

  // Sync inputValue with controlled value prop
  useEffect(() => {
    setInputValue(value ? (value.full_name || value.team_name || value.display_name) : '');
  }, [value]);

  // Filter options based on input
  const filteredOptions = inputValue
    ? options.filter(option => {
        const name = option.full_name || option.team_name || option.display_name;
        return name.toLowerCase().includes(inputValue.toLowerCase());
      }).slice(0, 10)
    : [];



  // Close dropdown on outside click
  useEffect(() => {
    const handleClickOutside = (event) => {
      if (wrapperRef.current && !wrapperRef.current.contains(event.target)) {
        setIsOpen(false);
        if (!value) setInputValue('');
      }
    };
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, [wrapperRef, value]);

  const handleSelect = (option) => {
    onSelect(option);
    setInputValue(option.full_name || option.team_name || option.display_name);
    setIsOpen(false);
  };

  const handleChange = (e) => {
    setInputValue(e.target.value);
    setIsOpen(true);
    if (e.target.value === '') onSelect(null);
  };

  return (
    <div className="w-full relative" ref={wrapperRef}>
      <label className="block text-sm font-medium text-gray-400 mb-1">{label}</label>
      <input
        type="text"
        value={inputValue}
        onChange={handleChange}
        onFocus={() => setIsOpen(true)}
        disabled={disabled}
        placeholder={`Search for a ${label.toLowerCase()}...`}
        className="w-full p-3 bg-gray-800 border border-gray-700 rounded-lg shadow-sm focus:ring-indigo-500 focus:border-indigo-500 transition"
      />
      {isOpen && inputValue && (
        <ul className="absolute z-10 w-full bg-gray-800 border border-gray-700 rounded-md mt-1 max-h-60 overflow-y-auto shadow-lg">
          {filteredOptions.length > 0 ? (
            filteredOptions.map((option) => (
              <li
                key={option.id}
                onClick={() => handleSelect(option)}
                className="px-4 py-2 hover:bg-indigo-600 cursor-pointer"
              >
                {option.full_name || option.team_name || option.display_name}
              </li>
            ))
          ) : (
            <li className="px-4 py-2 text-gray-500">No results found</li>
          )}
        </ul>
      )}
    </div>
  );
};

export default SearchableInput;
