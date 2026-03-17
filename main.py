import os
import json
import asyncio
from datetime import datetime, timedelta
from typing import List, Dict, Any
from fastapi import FastAPI, Request, HTTPException, UploadFile, File
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
import anthropic

app = FastAPI()

def load_json(path: str, default=None):
    """Safely load JSON with fallback"""
    try:
        with open(path, 'r') as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return default if default is not None else []

# Load mock data
sample_emails = load_json('data/sample_emails.json', [])
project_context = load_json('data/project_context.json', [])

@app.get("/", response_class=HTMLResponse)
async def dashboard():
    """Serve main dashboard"""
    with open('index.html', 'r') as f:
        return HTMLResponse(content=f.read())

@app.get("/api/sample-emails")
async def get_sample_emails():
    """Return sample email data for demo"""
    return {"emails": sample_emails[:5]}  # Return first 5 for demo

@app.post("/analyze-emails")
async def analyze_emails(request: Request):
    """Process emails with Claude analysis"""
    try:
        body = await request.json()
        emails = body.get("emails", [])
        
        if not emails:
            return {"error": "No emails provided"}
        
        # Prepare email text for analysis
        email_text = ""
        for i, email in enumerate(emails, 1):
            email_text += f"Email {i}:\n"
            email_text += f"From: {email.get('sender', 'Unknown')}\n"
            email_text += f"Subject: {email.get('subject', 'No Subject')}\n"
            email_text += f"Body: {email.get('body', '')}\n"
            email_text += f"Date: {email.get('timestamp', 'Unknown')}\n\n"
        
        # Claude API call
        client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
        
        system_prompt = """You are an AI assistant for Hudson & Crane, an interior design firm. Analyze the provided emails and return a JSON response with this exact structure:

{
  "analyzed_emails": [
    {
      "email_index": 1,
      "category": "client_inquiry|vendor_update|order_confirmation|scheduling|other",
      "priority": "high|medium|low",
      "lead_score": "hot|warm|cold|n/a",
      "key_details": {
        "budget_mentioned": "amount or 'none'",
        "timeline": "timeframe or 'none'",
        "project_scope": "description or 'none'",
        "contact_required": true/false
      },
      "summary": "Brief 1-sentence summary"
    }
  ]
}

Focus on:
1. Client inquiries = potential new business (hot/warm/cold leads)
2. Vendor communications = operational tracking
3. Order confirmations = project management
4. Priority based on urgency and business impact
5. Extract budget, timeline, scope when mentioned"""

        message = client.messages.create(
            model=os.environ.get("ANTHROPIC_MODEL", "claude-3-sonnet-20241022"),
            max_tokens=2000,
            system=system_prompt,
            messages=[{"role": "user", "content": email_text}]
        )
        
        # Parse Claude response
        try:
            analysis = json.loads(message.content[0].text)
            return analysis
        except json.JSONDecodeError:
            # Fallback if JSON parsing fails
            return {
                "analyzed_emails": [
                    {
                        "email_index": i+1,
                        "category": "other",
                        "priority": "medium",
                        "lead_score": "n/a",
                        "key_details": {
                            "budget_mentioned": "none",
                            "timeline": "none", 
                            "project_scope": "none",
                            "contact_required": True
                        },
                        "summary": f"Email from {email.get('sender', 'Unknown')}"
                    } for i, email in enumerate(emails)
                ]
            }
            
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Analysis failed: {str(e)}")

@app.post("/generate-tasks")
async def generate_tasks(request: Request):
    """Convert email analysis into actionable tasks"""
    try:
        body = await request.json()
        analysis = body.get("analysis", {})
        
        if not analysis:
            return {"error": "No analysis provided"}
        
        # Prepare analysis for task generation
        analysis_text = json.dumps(analysis, indent=2)
        
        # Claude API call for task generation
        client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
        
        system_prompt = """You are a task management assistant for Hudson & Crane interior design firm. Based on the email analysis provided, generate actionable tasks. Return a JSON response with this exact structure:

{
  "tasks": [
    {
      "title": "Clear, actionable task title",
      "description": "Brief description of what needs to be done",
      "priority": "high|medium|low",
      "deadline": "YYYY-MM-DD",
      "category": "client_follow_up|vendor_coordination|project_management|admin",
      "estimated_time": "15 min|30 min|1 hour|2+ hours",
      "related_email": 1
    }
  ]
}

Task generation rules:
1. Client inquiries → Follow-up calls/emails within 24-48 hours
2. Vendor updates → Coordinate with project timeline, update clients if needed
3. Order confirmations → Verify details, update project status
4. High priority emails → Same-day tasks
5. Medium priority → 2-3 day deadline
6. Low priority → 1 week deadline
7. Each task should be specific and actionable"""

        message = client.messages.create(
            model=os.environ.get("ANTHROPIC_MODEL", "claude-3-sonnet-20241022"),
            max_tokens=2000,
            system=system_prompt,
            messages=[{"role": "user", "content": f"Email Analysis:\n{analysis_text}"}]
        )
        
        # Parse Claude response
        try:
            tasks = json.loads(message.content[0].text)
            return tasks
        except json.JSONDecodeError:
            # Fallback task generation
            analyzed_emails = analysis.get("analyzed_emails", [])
            fallback_tasks = []
            
            for email in analyzed_emails:
                if email.get("priority") == "high":
                    deadline = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
                elif email.get("priority") == "medium":
                    deadline = (datetime.now() + timedelta(days=3)).strftime("%Y-%m-%d")
                else:
                    deadline = (datetime.now() + timedelta(days=7)).strftime("%Y-%m-%d")
                
                fallback_tasks.append({
                    "title": f"Follow up on {email.get('category', 'email').replace('_', ' ')}",
                    "description": email.get("summary", "Review and respond to email"),
                    "priority": email.get("priority", "medium"),
                    "deadline": deadline,
                    "category": "client_follow_up" if "client" in email.get("category", "") else "admin",
                    "estimated_time": "30 min",
                    "related_email": email.get("email_index", 1)
                })
            
            return {"tasks": fallback_tasks}
            
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Task generation failed: {str(e)}")

if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run(app, host="0.0.0.0", port=port)