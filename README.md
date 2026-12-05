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
| Bushfire Forecasting | Dataset validation, model development, training, evaluation, and prediction schemas |
| Data Engineering | Data collection, ETL pipelines, data quality, storage, and pipeline automation |
| Full Stack | Frontend and backend development, API integration, dashboard functionality, and data visualisation |
| Misinformation Detection | Social media data analysis, misinformation classification, urgency detection, and model evaluation |
 
---

## GitHub Version Control Guidelines

This document outlines the version control strategy used in this project. It defines branch structure, development workflow, pull request process, and access control to ensure consistency across the team.

## 1. Branch Structure

The repository uses the following branches:

1. main — The sole active integration branch containing reviewed and approved code.
2. feat/ — Task specific branches for new features and development work.
3. fix/ — Task specific branches for bug fixes.
4. backup — A backup branch maintained by Code Integration Leads 
5. archive/developer-2026-12-05 — Historical archive of the former developer branch.

New development branches must be created from the latest main. The developer branch is being retired and must no longer be used for integration.
   
## 2. Branch Creation

Each new task must begin with a separate branch created from the latest main.

Naming conventions:

1. feat/task-id-task-name
2. fix/issue-id-issue-name

Branch names should clearly identify the task or issue being addressed.
This approach keeps development work isolated and improves traceability.

## 3. Development Process

Each developer should follow these steps:

1. Pull the latest code from the main branch
2. Create a new task-based branch
3. Complete the assigned work within that branch
4. Commit changes with clear and meaningful commit messages
5. Push the branch to GitHub
6. Create a pull request targeting the official repository's main branch.

## 4. Pull Request Process

Once the task is complete, a pull request must be created from the feat or fix branch into the main branch.

Each pull request should include:

 1. A clear title with task or issue ID
 2. A short description of the changes
 3. Details of affected files or modules
 4. Confirmation that testing has been completed

Pull requests must be approved by two peer reviewers, with at least one being a Stream or Code Integration Lead.
The final merge must be performed by a Stream or Code Integration Lead.

## 5. Review and Approval

Before approval, reviewers should check:

 1. Code quality and readability
 2. Branch conflicts
 3. Naming consistency
 4. Build and test results
 5. No unintended changes to unrelated files

Only approved pull requests can be merged.

## 6. Merging Rules

 1. Do not commit or merge directly into main outside the approved pull request process.
 2. Resolve merge conflicts and failing required checks before merging.
 3. Keep changes focused on the task described in the pull request.
 4. Only authorised maintainers or leads should complete merges after the required approvals.
    
## 7. Backup and Safety

The backup branch is intended to preserve a previously validated version of the project.

1. The branch should only be updated after a stable, approved version has been integrated into main.
2. Updates should be coordinated by the Code Integration Leads.
3. The branch provides a recovery reference if problems arise in the active codebase.

## 8. Archive and Recovery

The former developer branch has been preserved in archive/developer-2026-12-05.

This archive contains historical code, documentation, research, and commits from the former development branch.

1. The archive is retained for historical reference and recovery.
2. It must not be used for active development or integration.
3. Any historical functionality required in the future must be reviewed and introduced through a new pull request targeting main.
4. The archive should be protected against accidental modification or deletion by a repository administrator.
   
## 9. Access Control

Access to main and other critical branches should be restricted through GitHub branch protection rules or rulesets wherever possible.
Developers may manage their own task branches but must follow the required review and approval process before changes are integrated.
Only authorised leads or repository maintainers should merge approved pull requests into main.