import pandas as pd
import numpy as np
import os

def main():
    """
    Example main function that demonstrates safe execution with os, pandas, and numpy.
    This function performs basic data operations and demonstrates os functionality.
    """
    # Demonstrate os functionality
    print("Current working directory:", os.getcwd())
    print("Environment variables available:", len(os.environ))
    print()
    
    # Create a simple DataFrame
    data = {
        'name': ['Alice', 'Bob', 'Charlie', 'Diana'],
        'age': [25, 30, 35, 28],
        'city': ['New York', 'London', 'Tokyo', 'Paris']
    }
    
    df = pd.DataFrame(data)
    print("Original DataFrame:")
    print(df)
    print()
    
    # Perform some operations
    df['age_squared'] = df['age'] ** 2
    df['name_length'] = df['name'].str.len()
    
    print("DataFrame with calculated columns:")
    print(df)
    print()
    
    # Use numpy for some calculations
    ages = df['age'].values
    mean_age = np.mean(ages)
    std_age = np.std(ages)
    
    print(f"Age statistics:")
    print(f"Mean age: {mean_age:.2f}")
    print(f"Standard deviation: {std_age:.2f}")
    print()
    
    # Filter data
    young_people = df[df['age'] < 30]
    print("People under 30:")
    print(young_people)
    
    return "Script executed successfully with os, pandas, and numpy!"
