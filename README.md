# JobScout AI

A smart job search tool that matches your skills with job requirements using AI.

## Features

- Search jobs across multiple companies
- Extract skills from job descriptions using OpenAI GPT-4
- Parse resume and match skills with job requirements
- Calculate skill match percentage using semantic matching
- Export results to text file

## Setup

1. Clone the repository
2. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
3. Create a `.env` file with your API keys:
   ```ini
   RAPIDAPI_KEY=your_rapidapi_key
   RAPIDAPI_HOST=jsearch.p.rapidapi.com
   OPENAI_API_KEY=your_openai_key
   ```

## Usage

Run the Streamlit app:
```bash
streamlit run app.py
```

## Technologies Used

- Python
- Streamlit
- OpenAI GPT-4
- RapidAPI JSearch
- PyPDF2 for PDF parsing
