"""
Real Integration Tests for Taiga MCP Tools

This module contains integration tests that verify the MCP tools work correctly
with a real Taiga instance. These tests are designed to validate the parameter
passing and API interactions.

To run these tests:
1. Set up environment variables or update TEST_* constants
2. Run: pytest tests/test_real_integration.py -v -m integration
"""

import pytest
import uuid
import time
import os
from typing import Dict, Any

# Import the server module
import src.server as server

# Test configuration - can be overridden with environment variables
TEST_HOST = os.getenv("TAIGA_TEST_HOST", "http://localhost:9000")
TEST_USERNAME = os.getenv("TAIGA_TEST_USERNAME", "test")
TEST_PASSWORD = os.getenv("TAIGA_TEST_PASSWORD", "test")

# Skip all tests if not in integration test mode
pytestmark = pytest.mark.integration


class TestTaigaRealIntegration:
    """Integration tests for Taiga MCP tools using real API calls"""

    @pytest.fixture(scope="class")
    def session_id(self) -> str:
        """Create a session for all tests in this class"""
        result = server.login(TEST_HOST, TEST_USERNAME, TEST_PASSWORD)
        session_id = result["session_id"]
        yield session_id
        # Cleanup: logout after all tests
        try:
            server.logout(session_id)
        except Exception as e:
            print(f"Warning: Cleanup logout failed: {e}")

    @pytest.fixture(scope="class")
    def project_id(self, session_id: str) -> int:
        """Get or create a test project"""
        projects = server.list_projects(session_id)
        assert len(projects) > 0, "No projects found - need at least one project for testing"
        return projects[0]["id"]

    def test_01_login_and_session_status(self):
        """Test login creates valid session and session_status works"""
        # Login
        result = server.login(TEST_HOST, TEST_USERNAME, TEST_PASSWORD)
        assert "session_id" in result
        session_id = result["session_id"]

        # Check session status
        status = server.session_status(session_id)
        assert status["status"] == "active"
        assert "username" in status

        # Cleanup
        server.logout(session_id)

    def test_02_list_projects(self, session_id: str):
        """Test listing projects"""
        projects = server.list_projects(session_id)
        assert isinstance(projects, list)
        assert len(projects) > 0
        
        # Verify project structure
        project = projects[0]
        assert "id" in project
        assert "name" in project

    def test_03_get_project(self, session_id: str, project_id: int):
        """Test getting a specific project"""
        project = server.get_project(session_id, project_id)
        assert project["id"] == project_id
        assert "name" in project
        assert "description" in project

    def test_04_create_task_basic(self, session_id: str, project_id: int):
        """Test creating a task with basic parameters"""
        subject = f"Test Task {uuid.uuid4()}"
        
        # Create task
        task = server.create_task(session_id, project_id, subject)
        
        assert "id" in task
        assert task["subject"] == subject
        assert task["project"] == project_id
        
        task_id = task["id"]
        
        # Verify task was created by fetching it
        fetched_task = server.get_task(session_id, task_id)
        assert fetched_task["id"] == task_id
        assert fetched_task["subject"] == subject
        
        # Cleanup: delete task
        try:
            server.delete_task(session_id, task_id)
        except Exception as e:
            print(f"Warning: Cleanup delete_task failed: {e}")

    def test_05_create_task_with_description(self, session_id: str, project_id: int):
        """Test creating a task with description (kwarg)"""
        subject = f"Test Task with Description {uuid.uuid4()}"
        description = "This is a test task with a description"
        
        # Create task with description
        task = server.create_task(
            session_id, 
            project_id, 
            subject, 
            description=description
        )
        
        assert "id" in task
        assert task["subject"] == subject
        assert task["description"] == description
        
        task_id = task["id"]
        
        # Cleanup
        try:
            server.delete_task(session_id, task_id)
        except Exception as e:
            print(f"Warning: Cleanup delete_task failed: {e}")

    def test_06_list_tasks(self, session_id: str, project_id: int):
        """Test listing tasks for a project"""
        # Create a task first
        subject = f"Test Task for List {uuid.uuid4()}"
        task = server.create_task(session_id, project_id, subject)
        task_id = task["id"]
        
        try:
            # List tasks
            tasks = server.list_tasks(session_id, project_id)
            assert isinstance(tasks, list)
            
            # Find our created task
            found = any(t["id"] == task_id for t in tasks)
            assert found, f"Created task {task_id} not found in list"
            
        finally:
            # Cleanup
            try:
                server.delete_task(session_id, task_id)
            except Exception as e:
                print(f"Warning: Cleanup delete_task failed: {e}")

    def test_07_update_task(self, session_id: str, project_id: int):
        """Test updating a task"""
        # Create a task
        original_subject = f"Original Subject {uuid.uuid4()}"
        task = server.create_task(session_id, project_id, original_subject)
        task_id = task["id"]
        
        try:
            # Update the task
            new_subject = f"Updated Subject {uuid.uuid4()}"
            updated_task = server.update_task(
                session_id, 
                task_id, 
                subject=new_subject
            )
            
            assert updated_task["id"] == task_id
            assert updated_task["subject"] == new_subject
            
            # Verify the update by fetching
            fetched_task = server.get_task(session_id, task_id)
            assert fetched_task["subject"] == new_subject
            
        finally:
            # Cleanup
            try:
                server.delete_task(session_id, task_id)
            except Exception as e:
                print(f"Warning: Cleanup delete_task failed: {e}")

    def test_08_create_user_story_basic(self, session_id: str, project_id: int):
        """Test creating a user story"""
        subject = f"Test User Story {uuid.uuid4()}"
        
        # Create user story
        story = server.create_user_story(session_id, project_id, subject)
        
        assert "id" in story
        assert story["subject"] == subject
        assert story["project"] == project_id
        
        story_id = story["id"]
        
        # Verify story was created
        fetched_story = server.get_user_story(session_id, story_id)
        assert fetched_story["id"] == story_id
        assert fetched_story["subject"] == subject
        
        # Cleanup
        try:
            server.delete_user_story(session_id, story_id)
        except Exception as e:
            print(f"Warning: Cleanup delete_user_story failed: {e}")

    def test_09_create_user_story_with_kwargs(self, session_id: str, project_id: int):
        """Test creating a user story with additional parameters"""
        subject = f"Test User Story with Details {uuid.uuid4()}"
        description = "This is a detailed test user story"
        
        # Create user story with kwargs
        story = server.create_user_story(
            session_id, 
            project_id, 
            subject,
            description=description
        )
        
        assert "id" in story
        assert story["subject"] == subject
        assert story["description"] == description
        
        story_id = story["id"]
        
        # Cleanup
        try:
            server.delete_user_story(session_id, story_id)
        except Exception as e:
            print(f"Warning: Cleanup delete_user_story failed: {e}")

    def test_10_list_user_stories(self, session_id: str, project_id: int):
        """Test listing user stories"""
        # Create a user story
        subject = f"Test Story for List {uuid.uuid4()}"
        story = server.create_user_story(session_id, project_id, subject)
        story_id = story["id"]
        
        try:
            # List stories
            stories = server.list_user_stories(session_id, project_id)
            assert isinstance(stories, list)
            
            # Find our created story
            found = any(s["id"] == story_id for s in stories)
            assert found, f"Created story {story_id} not found in list"
            
        finally:
            # Cleanup
            try:
                server.delete_user_story(session_id, story_id)
            except Exception as e:
                print(f"Warning: Cleanup delete_user_story failed: {e}")

    def test_11_update_user_story(self, session_id: str, project_id: int):
        """Test updating a user story"""
        # Create a story
        original_subject = f"Original Story {uuid.uuid4()}"
        story = server.create_user_story(session_id, project_id, original_subject)
        story_id = story["id"]
        
        try:
            # Update the story
            new_subject = f"Updated Story {uuid.uuid4()}"
            updated_story = server.update_user_story(
                session_id, 
                story_id, 
                subject=new_subject
            )
            
            assert updated_story["id"] == story_id
            assert updated_story["subject"] == new_subject
            
        finally:
            # Cleanup
            try:
                server.delete_user_story(session_id, story_id)
            except Exception as e:
                print(f"Warning: Cleanup delete_user_story failed: {e}")

    def test_12_create_epic(self, session_id: str, project_id: int):
        """Test creating an epic"""
        subject = f"Test Epic {uuid.uuid4()}"
        
        # Create epic
        epic = server.create_epic(session_id, project_id, subject)
        
        assert "id" in epic
        assert epic["subject"] == subject
        
        epic_id = epic["id"]
        
        # Verify epic was created
        fetched_epic = server.get_epic(session_id, epic_id)
        assert fetched_epic["id"] == epic_id
        
        # Cleanup
        try:
            server.delete_epic(session_id, epic_id)
        except Exception as e:
            print(f"Warning: Cleanup delete_epic failed: {e}")

    def test_13_list_issues(self, session_id: str, project_id: int):
        """Test listing issues for a project"""
        issues = server.list_issues(session_id, project_id)
        assert isinstance(issues, list)
        # Note: May be empty if no issues exist

    def test_14_get_issue_metadata(self, session_id: str, project_id: int):
        """Test getting issue metadata (statuses, priorities, etc.)"""
        # Get issue statuses
        statuses = server.get_issue_statuses(session_id, project_id)
        assert isinstance(statuses, list)
        assert len(statuses) > 0
        
        # Get issue priorities
        priorities = server.get_issue_priorities(session_id, project_id)
        assert isinstance(priorities, list)
        assert len(priorities) > 0
        
        # Get issue severities
        severities = server.get_issue_severities(session_id, project_id)
        assert isinstance(severities, list)
        assert len(severities) > 0
        
        # Get issue types
        types = server.get_issue_types(session_id, project_id)
        assert isinstance(types, list)
        assert len(types) > 0

    def test_15_list_milestones(self, session_id: str, project_id: int):
        """Test listing milestones"""
        milestones = server.list_milestones(session_id, project_id)
        assert isinstance(milestones, list)
        # Note: May be empty if no milestones exist

    def test_16_get_project_members(self, session_id: str, project_id: int):
        """Test getting project members"""
        members = server.get_project_members(session_id, project_id)
        assert isinstance(members, list)
        assert len(members) > 0  # Should have at least the current user

    def test_17_error_handling_invalid_task_id(self, session_id: str):
        """Test error handling for invalid task ID"""
        with pytest.raises(Exception):
            server.get_task(session_id, 999999999)

    def test_18_error_handling_invalid_session(self):
        """Test error handling for invalid session"""
        fake_session_id = str(uuid.uuid4())
        with pytest.raises(Exception):
            server.list_projects(fake_session_id)


# Standalone test function for quick verification
def test_quick_verification():
    """Quick verification test that can be run standalone"""
    print(f"\nTesting connection to: {TEST_HOST}")
    print(f"Username: {TEST_USERNAME}")
    
    try:
        result = server.login(TEST_HOST, TEST_USERNAME, TEST_PASSWORD)
        print(f"✓ Login successful: {result}")
        
        session_id = result["session_id"]
        
        status = server.session_status(session_id)
        print(f"✓ Session status: {status}")
        
        projects = server.list_projects(session_id)
        print(f"✓ Found {len(projects)} projects")
        
        if projects:
            project_id = projects[0]["id"]
            print(f"✓ Using project ID: {project_id}")
            
            # Test task creation
            subject = f"Quick Test Task {uuid.uuid4()}"
            task = server.create_task(session_id, project_id, subject)
            print(f"✓ Created task: {task['id']}")
            
            # Cleanup
            server.delete_task(session_id, task["id"])
            print(f"✓ Deleted task")
        
        server.logout(session_id)
        print(f"✓ Logged out")
        
        print("\n✅ All quick verification tests passed!")
        
    except Exception as e:
        print(f"\n❌ Test failed: {e}")
        raise


if __name__ == "__main__":
    # Run quick verification when executed directly
    test_quick_verification()


