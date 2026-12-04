# FireFusion 🔥
### AI-Driven Bushfire Forecasting Platform
**Deakin University SIT Capstone | InnovAIte | Trimester 3, 2026**
 
---
 
## Overview
 
FireFusion is a capstone research project that combines AI-powered bushfire spread forecasting with misinformation detection to support emergency decision-making in Victoria, Australia. The platform prototypes an integrated dashboard that visualises both physical fire risks and emerging information risks during bushfire events.
 
The primary focus for Sprint 1 is to improve and integrate the **bushfire forecasting pipeline**, including model validation, data processing, API compatibility, and dashboard integration. Development also continues across the misinformation detection and supporting infrastructure components.

---
 
## Project Goals
 
1. Improve and validate the ConvLSTM bushfire forecasting model using historical fire, weather, and environmental datasets.
2. Evaluate model performance through appropriate metrics, training experiments, and documented results.
3. Strengthen data engineering pipelines for reliable collection, processing, and preparation of model inputs.
4. Improve backend APIs and establish consistent data contracts between AI models, backend services, and the frontend.
5. Develop the FireFusion dashboard to visualise forecast outputs, fire-risk information, and misinformation indicators.
6. Improve repository integration, automated testing, documentation, and deployment readiness.
 
> **Scope note:** This project focuses on feasibility and prototype development only. Live integration with emergency management systems or statewide deployment is out of scope. The final deliverable is a working proof-of-concept dashboard with clear documentation and a roadmap for future development.
 
---
 
## Team Structure
 
| Stream | Responsibilities |
|---|---|
| AI Modelling | Dataset validation, model development, training, evaluation, and prediction schemas |
| Data Engineering | Data collection, ETL pipelines, data quality, storage, and pipeline automation |
| Full Stack | Frontend and backend development, API integration, dashboard functionality, and data visualisation |
| Misinformation Detection | Social media data analysis, misinformation classification, urgency detection, and model evaluation |
 
---

## GitHub Version Control Guidelines

This document outlines the version control strategy used in this project. It defines branch structure, development workflow, pull request process, and access control to ensure consistency across the team.

## 1. Branch Structure

The repository uses the following branches:

1. main - Contains production-ready and approved code only.
2. release - Used for release preparation, final testing, and validation.
3. backup - Maintains a stable backup copy of the project.
4. feature - Task-based branches created for individual development work.
5. bugfix - Branches created to fix defects or issues.

   
## 2. Branch Creation

Each new task must begin with a separate branch created from the main branch.

Naming conventions
 1. feature-taskId-task-name
 2. bugfix-issueId-issue-name

This approach keeps development work isolated and improves traceability.

## 3. Development Process

Each developer should follow these steps:

1. Pull the latest code from the main branch
2. Create a new task-based branch
3. Complete the assigned work within that branch
4. Commit changes with clear and meaningful commit messages
5. Push the branch to GitHub

## 4. Pull Request Process

Once the task is complete, a pull request must be created from the feature or bugfix branch into the main branch.

Each pull request should include:

 1. A clear title with task or issue ID
 2. A short description of the changes
 3. Details of affected files or modules
 4. Confirmation that testing has been completed

At least two integration lead or an approved reviewer must review the pull request before merging.

## 5. Review and Approval

Before approval, reviewers should check:

 1. Code quality and readability
 2. Branch conflicts
 3. Naming consistency
 4. Build and test results
 5. No unintended changes to unrelated files

Only approved pull requests should be merged.

## 6. Merging Rules

 1. Do not commit or merge directly into main outside the approved pull request process.
 2. Resolve merge conflicts and failing required checks before merging.
 3. Keep changes focused on the task described in the pull request.
 4. Only authorised maintainers or leads should complete merges after the required approvals.

### 7. Release and Maintenance

Releases are prepared from reviewed code integrated into main.

Any additional release or maintenance branches should be created only when needed and agreed upon by the project leads.
    
## 8. Backup and Safety

The backup branch maintains a recent stable version of the project.

1. It should be updated only after stable and approved releases
2. It provides a fallback option in case of issues in other branches

The former developer branch is preserved in archive/developer-2026-12-05.
This archive contains historical code, documentation, and research from the retired development branch.
   
### 9. Access Control

Access to main and other critical branches should be restricted through GitHub branch protection rules or rulesets wherever possible.
Developers may manage their own task branches but must follow the required review and approval process before changes are integrated.
Branch protection rules should be enabled wherever possible to enforce these controls.
 
