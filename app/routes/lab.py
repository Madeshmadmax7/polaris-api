"""
Polaris Lab — Code Execution & Verification API Routes
Provides sandboxed code execution, coding task management, and
automated code verification for the interactive Lab IDE.
"""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from typing import Optional, List

from sqlalchemy.orm import Session
from app.config.database import get_db
from app.utils.auth import get_current_user
from app.services.sandbox_service import execute_code
from app.services.code_verifier import verify_code, VerificationResult
from app.models.models import User, CodingTask, CodingSubmission

router = APIRouter(prefix="/api/lab", tags=["Lab IDE"])


# ── Request / Response Schemas ───────────────────────────────

class CodeExecutionRequest(BaseModel):
    """Request to execute code in the sandbox."""
    code: str = Field(..., min_length=1, max_length=50000, description="Source code to execute")
    language: str = Field(default="python", description="Programming language: python | javascript")
    chapter_id: Optional[str] = Field(default=None, description="Associated chapter ID for context")


class CodeExecutionResponse(BaseModel):
    """Response from code execution."""
    stdout: str
    stderr: str
    exit_code: int
    execution_time_ms: float
    timed_out: bool
    language: str


class CodeSubmitRequest(BaseModel):
    """Request to submit code for verification."""
    task_id: str = Field(..., description="Coding task ID to submit against")
    code: str = Field(..., min_length=1, max_length=50000, description="Source code to verify")
    language: str = Field(default="python", description="Programming language")


class TestCaseResultSchema(BaseModel):
    input_data: str = ""
    expected: str = ""
    actual: str = ""
    passed: bool = False


class VerificationResponse(BaseModel):
    """Response from code verification."""
    submission_id: str
    passed: bool
    score: int
    total_tests: int
    passed_tests: int
    test_results: list = []
    failed_tests: list = []
    feedback: str
    ai_review: Optional[str] = None
    execution_time_ms: float
    status: str = "Accepted"  # Accepted | Wrong Answer | Time Limit Exceeded | Compilation Error | Runtime Error


class CodingTaskResponse(BaseModel):
    """Coding task details for the frontend."""
    id: str
    chapter_number: int
    task_index: int
    title: str
    description: str
    difficulty: str
    language: str
    starter_code: str
    hints: list = []
    sample_test_cases: list = []  # Visible sample cases (input & expected_output)
    test_count: int = 0
    best_score: Optional[int] = None
    solved: bool = False

    class Config:
        from_attributes = True


class SubmissionHistoryItem(BaseModel):
    id: str
    passed: bool
    score: int
    total_tests: int
    passed_tests: int
    feedback: str
    created_at: str

    class Config:
        from_attributes = True


# ── Endpoints ────────────────────────────────────────────────

@router.post("/execute", response_model=CodeExecutionResponse)
async def run_code(
    payload: CodeExecutionRequest,
    user=Depends(get_current_user),
):
    """
    Execute user-submitted code in a sandboxed environment.
    
    - **Python**: Runs in an isolated subprocess with 10s timeout, no network/file access.
    - **JavaScript**: Should be executed client-side in the browser. Returns an error if called here.
    """
    result = await execute_code(payload.code, payload.language)

    return CodeExecutionResponse(
        stdout=result.stdout,
        stderr=result.stderr,
        exit_code=result.exit_code,
        execution_time_ms=result.execution_time_ms,
        timed_out=result.timed_out,
        language=result.language,
    )


@router.get("/tasks/{plan_id}/{chapter_num}", response_model=List[CodingTaskResponse])
async def get_chapter_tasks(
    plan_id: str,
    chapter_num: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Get all coding tasks for a specific study plan chapter."""
    tasks = db.query(CodingTask).filter(
        CodingTask.study_plan_id == plan_id,
        CodingTask.chapter_number == chapter_num,
    ).order_by(CodingTask.task_index).all()

    result = []
    for task in tasks:
        # Check if user has solved this task
        best_submission = db.query(CodingSubmission).filter(
            CodingSubmission.task_id == task.id,
            CodingSubmission.user_id == user.id,
        ).order_by(CodingSubmission.score.desc()).first()

        raw_cases = task.test_cases or []
        # Expose sample cases (up to 3 non-hidden ones)
        sample_cases = [
            {"input": str(tc.get("input", "")), "expected_output": str(tc.get("expected_output", ""))}
            for tc in raw_cases if not tc.get("is_hidden", False)
        ]
        if not sample_cases and raw_cases:
            sample_cases = [
                {"input": str(tc.get("input", "")), "expected_output": str(tc.get("expected_output", ""))}
                for tc in raw_cases[:3]
            ]

        result.append(CodingTaskResponse(
            id=task.id,
            chapter_number=task.chapter_number,
            task_index=task.task_index,
            title=task.title,
            description=task.description,
            difficulty=task.difficulty,
            language=task.language,
            starter_code=task.starter_code,
            hints=task.hints or [],
            sample_test_cases=sample_cases,
            test_count=len(raw_cases),
            best_score=best_submission.score if best_submission else None,
            solved=best_submission.passed if best_submission else False,
        ))

    return result


@router.get("/plan-tasks/{plan_id}", response_model=List[CodingTaskResponse])
async def get_plan_tasks(
    plan_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Get all coding tasks for an entire study plan across all chapters."""
    tasks = db.query(CodingTask).filter(
        CodingTask.study_plan_id == plan_id,
    ).order_by(CodingTask.chapter_number, CodingTask.task_index).all()

    result = []
    for task in tasks:
        best_submission = db.query(CodingSubmission).filter(
            CodingSubmission.task_id == task.id,
            CodingSubmission.user_id == user.id,
        ).order_by(CodingSubmission.score.desc()).first()

        raw_cases = task.test_cases or []
        sample_cases = [
            {"input": str(tc.get("input", "")), "expected_output": str(tc.get("expected_output", ""))}
            for tc in raw_cases if not tc.get("is_hidden", False)
        ]
        if not sample_cases and raw_cases:
            sample_cases = [
                {"input": str(tc.get("input", "")), "expected_output": str(tc.get("expected_output", ""))}
                for tc in raw_cases[:3]
            ]

        result.append(CodingTaskResponse(
            id=task.id,
            chapter_number=task.chapter_number,
            task_index=task.task_index,
            title=task.title,
            description=task.description,
            difficulty=task.difficulty,
            language=task.language,
            starter_code=task.starter_code,
            hints=task.hints or [],
            sample_test_cases=sample_cases,
            test_count=len(raw_cases),
            best_score=best_submission.score if best_submission else None,
            solved=best_submission.passed if best_submission else False,
        ))

    return result


@router.post("/submit", response_model=VerificationResponse)
async def submit_code(
    payload: CodeSubmitRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """
    Submit code for automated verification against a coding task.
    Runs test cases and optionally AI review. Returns detailed results.
    """
    try:
        task = db.query(CodingTask).filter(CodingTask.id == payload.task_id).first()
        if not task:
            raise HTTPException(status_code=404, detail="Coding task not found")

        # Run verification
        vr = await verify_code(
            user_code=payload.code,
            test_cases=task.test_cases or [],
            task_description=task.description,
            solution=task.solution or "",
            language=payload.language or task.language,
        )

        # Persist submission
        submission = CodingSubmission(
            user_id=user.id,
            task_id=task.id,
            code=payload.code,
            language=payload.language or task.language,
            passed=vr.passed,
            score=vr.score,
            total_tests=vr.total_tests,
            passed_tests=vr.passed_tests,
            test_results=vr.test_results,
            ai_feedback=vr.ai_review or "",
            execution_time_ms=vr.execution_time_ms,
        )
        db.add(submission)
        db.commit()
        db.refresh(submission)

        return VerificationResponse(
            submission_id=submission.id,
            passed=vr.passed,
            score=vr.score,
            total_tests=vr.total_tests,
            passed_tests=vr.passed_tests,
            test_results=vr.test_results,
            failed_tests=vr.failed_tests,
            feedback=vr.feedback,
            ai_review=vr.ai_review,
            execution_time_ms=vr.execution_time_ms,
            status=getattr(vr, 'status', 'Accepted'),
        )
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Verification error: {str(e)}")


@router.get("/submissions/{task_id}", response_model=List[SubmissionHistoryItem])
async def get_submissions(
    task_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Get submission history for a specific coding task."""
    submissions = db.query(CodingSubmission).filter(
        CodingSubmission.task_id == task_id,
        CodingSubmission.user_id == user.id,
    ).order_by(CodingSubmission.created_at.desc()).limit(20).all()

    return [
        SubmissionHistoryItem(
            id=s.id,
            passed=s.passed,
            score=s.score,
            total_tests=s.total_tests,
            passed_tests=s.passed_tests,
            feedback=s.ai_feedback or "",
            created_at=s.created_at.isoformat() if s.created_at else "",
        )
        for s in submissions
    ]


@router.get("/languages")
async def get_supported_languages(user=Depends(get_current_user)):
    """Return list of supported languages and their execution modes."""
    return {
        "languages": [
            {
                "id": "python",
                "name": "Python 3",
                "mode": "server",
                "description": "Executed on the server in a sandboxed subprocess",
                "file_extension": ".py",
            },
            {
                "id": "cpp",
                "name": "C++ 17",
                "mode": "server",
                "description": "Compiled with g++ -std=c++17 and executed on the server",
                "file_extension": ".cpp",
            },
            {
                "id": "java",
                "name": "Java",
                "mode": "server",
                "description": "Compiled with javac and executed on the server",
                "file_extension": ".java",
            },
            {
                "id": "javascript",
                "name": "JavaScript",
                "mode": "browser",
                "description": "Executed directly in the browser (no server needed)",
                "file_extension": ".js",
            },
            {
                "id": "html",
                "name": "HTML / CSS",
                "mode": "preview",
                "description": "Live preview rendered in an embedded iframe",
                "file_extension": ".html",
            },
        ]
    }
