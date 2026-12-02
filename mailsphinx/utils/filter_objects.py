import pandas as pd
import re

# MODEL CATEGORIES LEFT OUT OF THE ALL CLEAR CONTINGENCY TABLES AND THE WHOLE MODEL
# PERFORMANCE TIME SERIES SECTION. Baseline Protons IS THE DUM BUILT AFTER THE FACT FROM
# EACH OBSERVED EVENT (sphinxval dums.py: 'Baseline Protons' + ' CME'/' Flare'), SO ITS
# HITS/MISSES AND TIMELINES SAY NOTHING ABOUT FORECAST SKILL. ADD NAMES HERE TO HIDE MORE.
EMAIL_EXCLUDED_MODEL_CATEGORIES = ('Baseline Protons', 'Baseline Event')


def drop_email_excluded_models(df):
    """RETURN df WITHOUT ROWS WHOSE Model Category IS IN EMAIL_EXCLUDED_MODEL_CATEGORIES."""
    if df.empty or 'Model Category' not in df.columns:
        return df
    return df[~df['Model Category'].isin(EMAIL_EXCLUDED_MODEL_CATEGORIES)]

# FILTERING
def extract_common_substring(s):
    """
    Extract the common substring from a string by identifying the part
    that appears between spaces or underscores.

    Parameters
    ----------
    s : string

    Returns
    -------
    most_common : string

    leftover : string
    """
    # KNOWN MULTI-WORD PREFIXES THAT SHOULD BE TREATED AS A SINGLE CATEGORY.
    # IF THE STRING STARTS WITH ONE OF THESE, USE THE FULL PREFIX AS THE
    # CATEGORY RATHER THAN SPLITTING ON THE FIRST SPACE OR UNDERSCORE.
    known_prefixes = [
        'HESPERIA REleASE',
        'Baseline CME',
        'Baseline Flare',
        'Baseline Protons',
    ]
    for prefix in known_prefixes:
        if s.startswith(prefix):
            leftover = s[len(prefix):].lstrip(' _')
            return prefix, leftover

    parts = re.split(r'[ _]', s, maxsplit=1)
    most_common = s + ''
    leftover = ''
    if len(parts) > 1:
        # RETURN THE MOST COMMON SUBSTRING PART
        most_common = parts[0]
        leftover = parts[1]
    return most_common, leftover

def is_column_empty(df, column_name):
    """
    Determines if dataframe column is empty.
    
    Parameters
    ----------
    df : dataframe
    
    column_name : str

    Returns
    -------
    empty : bool
    """
    all_nan = df[column_name].isna().all()
    all_empty = df[column_name].apply(lambda x : x == '' or pd.isna(x)).all()
    empty = all_nan or all_empty
    return empty

def categorize_column(df, column_name, category_column_name, leftover_column_name):
    """
    Categorize strings in a DataFrame column based on a common substring.

    Parameters
    ----------
    df : dataframe

    column_name : str
    
    category_column_name : str
    
    leftover_column_name : str

    Returns
    -------
    df : dataframe
    """
    # Apply the common substring extraction to the specified column
    if df.empty:
        df[category_column_name] = None
        df[leftover_column_name] = None
        return df
    # SPLIT EACH DISTINCT VALUE ONCE AND MAP THE RESULT BACK ONTO THE ROWS
    parts = {value: extract_common_substring(value) for value in df[column_name].unique()}
    df[category_column_name] = df[column_name].map({k: v[0] for k, v in parts.items()})
    df[leftover_column_name] = df[column_name].map({k: v[1] for k, v in parts.items()})
    return df
