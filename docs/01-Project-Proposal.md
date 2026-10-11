# GearFlow: Media Equipment Lending & Project Scheduling System - Project Proposal
> **Course**: System Analysis and Design | Academic Year 2026-2027, Semester 1  
> **Submission stage**: Assignment 1 - Part I: Ideate & Requirements  
> **Document type**: Project Proposal / Ideation Report  
> **Deadline**: 2026/10/12 13:30  

---

## Contents

- [1. Project Identity](#1-project-identity)
- [2. Problem & Background](#2-problem--background)
  - [2.1 Business Background and Current Pain Points](#21-business-background-and-current-pain-points)
  - [2.2 Core Objectives and Value Proposition](#22-core-objectives-and-value-proposition)
  - [2.3 Project Scope and Boundaries](#23-project-scope-and-boundaries)
- [3. Solution Overview](#3-solution-overview)
  - [3.1 System Positioning and Design Principles](#31-system-positioning-and-design-principles)
  - [3.2 Role Model](#32-role-model)
  - [3.3 Core Functions and Main Features](#33-core-functions-and-main-features)
  - [3.4 Target Users and Usability Goals](#34-target-users-and-usability-goals)
- [4. Market & Competitor Analysis](#4-market--competitor-analysis)
- [5. Technology Stack](#5-technology-stack)
  - [5.1 Architecture and Technology Selection](#51-architecture-and-technology-selection)
  - [5.2 Equipment Identification and Automatic Numbering](#52-equipment-identification-and-automatic-numbering)
- [6. Implementation Planning](#6-implementation-planning)
  - [6.1 Development Methodology](#61-development-methodology)
  - [6.2 Team Organization and Responsibilities](#62-team-organization-and-responsibilities)
  - [6.3 Collaboration Toolchain](#63-collaboration-toolchain)
  - [6.4 Preliminary Schedule and Milestones](#64-preliminary-schedule-and-milestones)
- [7. Risks & Challenges](#7-risks--challenges)
  - [7.1 Technical Risks](#71-technical-risks)
  - [7.2 Team Organization and Management Risks](#72-team-organization-and-management-risks)
- [8. Professional Growth](#8-professional-growth)
- [9. AI Considerations & Reflection](#9-ai-considerations--reflection)
  - [9.1 Definition of the AI / Agent Role in the System](#91-definition-of-the-ai--agent-role-in-the-system)
  - [9.2 AI Tools Reflection](#92-ai-tools-reflection)

---

## 1. Project Identity

| Project item | Content |
| :--- | :--- |
| **Full Chinese name** | GearFlow: Media Team Equipment Lending & Project Scheduling System |
| **Full English name** | GearFlow: Media Equipment Lending & Project Scheduling System |
| **Name explanation** | **"Gear"** refers to photography and media equipment, while **"Flow"** represents the complete process of equipment requests, approval, check-out, use, return, and inspection. |
| **Group name** | Group 14 |
| **Group members** | Zeyuan Li (2451133); Haoyan Lan (2451142); Ang Li (2453356); Haoyu Wang (2452855) |
| **Supervisor** | Yan Liu |
| **Code repository and documentation** | An independent `GearFlow` Git repository containing the `docs/` deliverable documents and system engineering code |

---

## 2. Problem & Background

### 2.1 Business Background and Current Pain Points

GearFlow targets small and medium-sized media teams and independent studios that share equipment. School media societies are one possible use case. These teams rely on shared cameras, lenses, lighting, audio equipment, and other gear for their daily creative work. The following are problem hypotheses that the project plans to validate through interviews and workflow research; they are not yet treated as universally verified conclusions:

1. **Informal paper-based and verbal management**: Paper logbooks, verbal communication, or simple forms can lead to omissions and incorrect records. Lending and return procedures are difficult to verify and may be handled inconsistently.
2. **Poor visibility of schedule conflicts**: When multiple filming projects require the same equipment at overlapping times, a lack of advance visibility may mean that conflicts are discovered only shortly before filming or equipment collection, affecting production plans.
3. **Unclear responsibility and disputes over damage**: Without a rigorous inspection and evidence-recording process, it is difficult to determine responsibility for scratches, missing accessories, or other problems when equipment is returned.
4. **Disorganized asset records**: Without detailed asset classification and a unique numbering system, equipment of the same model may have different physical conditions and histories that are not transparent, making it difficult to reconcile records with physical assets.

### 2.2 Core Objectives and Value Proposition

GearFlow aims to replace the traditional paper-based and verbal lending process used by small and medium-sized media teams with a standardized equipment scheduling mechanism centered on filming projects:

- **Standardize equipment lending and return**: Record requests, approvals, physical handovers, returns, and inspections online to create a traceable management loop.
- **Make lending and handovers traceable**: Use permanent unique identifiers and transaction records to make equipment lending, handovers, inspections, and status changes clear and auditable.
- **Visualize and validate schedule conflicts**: Display conflict warnings and prevent requests that overlap with valid reservations from being submitted, helping teams adjust equipment schedules.
- **Clarify responsibility chains**: Define the handover responsibilities of the project Equipment Lead and the Equipment Library Administrator. Physical checks are performed by the administrator, supported by general storage records and evidence for abnormal damage, reducing responsibility disputes.
- **Use AI to assist equipment list preparation**: Recommend equipment types and accessories based on a filming description, helping the Equipment Lead identify possible omissions. Suggestions are added to a request only after human confirmation.

### 2.3 Project Scope and Boundaries

- **In scope**: An internal equipment management system for a single media team or studio, covering user management, two-level records for equipment types and instances, filming project management, item-level approval, check-out handover, independent return inspection, damage records, schedule conflict validation, and lightweight AI recommendations for equipment and accessories.
- **Out of scope**:
  - External commercial rental, deposits, billing, settlement, and compensation calculation.
  - Cross-organization sharing, multi-tenancy, transfers between equipment rooms, and public self-registration.
  - Native mobile applications, QR-code check-in/check-out, and IoT hardware integration.
  - Personal quick presets, physical equipment kits, in-app messaging, and proactive email notifications.
  - Scheduled maintenance, calibration plans, and complete repair work orders. The MVP retains only an unavailable-for-lending maintenance status and manual maintenance completion records.
  - AI-powered automatic approval, automatic request submission, automatic damage assessment, or automatic confirmation of physical handovers.

Personal quick presets, notifications, and maintenance are treated as future candidate features and will be reconsidered after the core lending and return workflow has been validated. Lightweight AI recommendations for equipment and accessories are included in the MVP. The boundaries above form the baseline scope of this proposal.

---

## 3. Solution Overview

### 3.1 System Positioning and Design Principles

#### 3.1.1 System Positioning

| Item | Description |
| :--- | :--- |
| **Project name** | GearFlow - "Gear" refers to photography and media equipment, while "Flow" represents the complete process of equipment requests, approval, check-out, use, return, and inspection |
| **Overview** | A shared equipment management system for a single media team or studio, providing end-to-end equipment request, approval, check-in/check-out, and inspection management organized around filming projects |
| **Target users** | Small and medium-sized media teams and independent studios with shared equipment; school media societies are one possible use case |
| **Core value** | Standardize project-based lending and return, trace handovers and inspections, validate schedule conflicts, and use AI to assist equipment list preparation |
| **Target platform** | Responsive web application accessed through a browser, with mobile support |

#### 3.1.2 Human Confirmation and System Assistance

Key business decisions, including approval, check-out confirmation, return inspection, and disposal, must be confirmed by authorized personnel. After a user action, the system performs rule validation, updates relevant statuses, and records logs; it does not make approval or physical inspection decisions on behalf of people. AI provides equipment and accessory suggestions only, and the Equipment Lead must confirm them before they can be added to a request.

The current physical condition of equipment and future reservations are managed separately. Equipment may be available in the storage room while also having multiple non-overlapping future reservations. Availability for a specified time period is determined jointly by valid reservations, current lending status, and equipment condition.

When a list is edited, the system displays schedule conflicts. If a conflict exists, the Equipment Lead must adjust the equipment or time period before submitting. The backend rechecks conflicts during both submission and approval to prevent stale page data or concurrent operations from creating overlapping reservations. Details such as whether pending applications temporarily reserve a time slot and whether handover buffer time is required between adjacent reservations will be defined in the SRS.

### 3.2 Role Model

The system uses a permission model combining global system roles with project-level identities:

#### 3.2.1 System Roles

| Role | Responsibilities |
| :--- | :--- |
| **System Administrator** | Manages all user accounts, including creation, deactivation, and role assignment, as well as system configuration |
| **Equipment Library Administrator** | Manages equipment records, approves equipment requests, confirms check-out/check-in, performs inspections, and records incidents |
| **Regular Member** | Creates filming projects, requests equipment, and participates in filming projects |

> [!NOTE]
> - Users in all system roles can be added to filming projects as project members.
> - User accounts are created centrally by the **System Administrator**. Public self-registration is not provided because the system is intended for a closed team.
> - Each user has only one system role.

#### 3.2.2 Project-Level Identities

| Identity | Description |
| :--- | :--- |
| **Equipment Lead** | The single person assigned within a project who edits the equipment list, submits approval requests, and coordinates equipment lending and return with the administrator offline |
| **Regular Participant** | Other members of the project |

> [!IMPORTANT]
> - A project also has a **creator** field. This is an informational attribute, not a project identity, and records who created the project.
> - By default, the creator is the Equipment Lead when a project is created, but this can be changed to another member.
> - The Equipment Lead edits lending requirements and submits the request. During approval, the administrator assigns or adjusts actual equipment instances, and the Equipment Lead confirms the adjustment.
> - Changes to approved equipment or dates require reconfirmation or reapproval, and the original records are retained for traceability.
> - The Equipment Lead is responsible for coordinating lending and return, but is not automatically the person responsible for damage.

### 3.3 Core Functions and Main Features

1. **Project-based management**: Replace scattered personal lending with a project as the scheduling unit, containing the filming period, member list, and equipment list.
2. **Two-level equipment model**:
   - **Equipment type (SPU)**: Common fields such as name, brand, model, category, description, and photo, plus fixed attributes for seven predefined categories.
   - **Equipment instance (SKU)**: A unique unit number, physical storage location, purchase date, close-up asset photo, serial number, and administrator notes. The asset photo is uploaded during initial registration and can be updated later.
3. **Standardized permanent numbering**: Use a `category abbreviation-4 digit sequence` format, such as `CAM-0001`. The system generates the number automatically, binds it permanently to the physical equipment, and never reuses it after disposal.
4. **Item-level approval and allocation**: The administrator approves or rejects each equipment item. The Equipment Lead may accept the approved portion or submit alternatives for rejected items. The administrator must obtain confirmation from the Equipment Lead when allocating actual equipment instances. Changes to approved equipment or dates require reconfirmation or reapproval and renewed conflict validation.
5. **Closed-loop check-out and return inspection**: The Equipment Library Administrator performs the main physical check and item-by-item handover inspection. During check-out and return, the administrator verifies accessories and makes an on-site assessment. The system records at least one general storage photo showing where the equipment is stored, or a storage-location description, avoiding burdensome item-by-item photography. If an abnormality is found during return, the administrator records a damage level, such as minor, moderate, or severe, together with a description and close-up photo. Responsibility may remain pending confirmation, with later conclusions and change history retained.
6. **Independent equipment tracking**: The project acts as a container, while each equipment instance has an independent return and inspection record. An individual item can be returned early without waiting for the entire project to be completed.
7. **Lightweight AI equipment recommendations**: The Equipment Lead enters the filming scenario, number of people, and requirements. AI recommends equipment types and accessories with explanations of their purposes. After review, editing, and confirmation by the Equipment Lead, the suggestions are added to the list. The system then recommends actual instances based on inventory and schedule availability.
8. **Information display and rule assistance**:

| Function | Description | Target roles |
| :--- | :--- | :--- |
| **Schedule conflict validation** | Display conflicts during editing, prevent submission when a conflict exists, and validate again during approval | Equipment Lead & Administrator |
| **Overdue equipment list** | Display equipment that has not been returned after the expected project period | Administrator |
| **Project schedule display** | Display project dates to members without enforcing notifications | All members |
| **Equipment usage log** | Record the complete usage history of each equipment instance | Administrator |
| **Dashboard / overview** | Summarize current equipment status counts, active projects, and similar information | Administrator |

### 3.4 Target Users and Usability Goals

- **Target users**: Small and medium-sized media teams and independent studios with shared equipment; school media societies are one possible use case.
- **Usability goals**:
  - Provide a clear interface centered on projects and equipment status.
  - Support equipment selection by type and rule-based recommendations of available instances, distinguishing this function from AI-generated equipment list suggestions.
  - Allow AI suggestions to be accepted, edited, or ignored item by item, and clearly indicate that they are not yet formal requests.
  - Use responsive design so that mobile browsers can support storage-room browsing, handover inspection, and general or abnormal-damage photography.
  - Invite five target users who are not involved in development. After no more than three minutes of instructions, they will use prepared accounts, project materials, and available equipment to complete a request containing three equipment categories. The target is for at least four users to complete it independently within five minutes without being operated by the test facilitator.
  - Test equipment search, handover registration, and photo upload on mobile browsers. Core operations should not depend on mouse hover, and pages should not contain obstructive horizontal scrolling.

These are planned validation targets and user testing has not yet been conducted. The team will revise the metrics and record the reasons based on trial results.

---

## 4. Market & Competitor Analysis

### 4.1 Similar Products and Alternatives

At this stage, the team conducted preliminary desk research using publicly available product information, reviewed on 2026-10-10. Product functions in the table below are based on official materials. The fit analysis represents hypotheses to be validated by the team; functions not shown publicly are not treated as unsupported.

| Comparison object | Publicly documented functions and strengths | Fit analysis for the GearFlow target scenario |
| :--- | :--- | :--- |
| **Cheqroom** | Provides equipment reservations, check-out/check-in, availability calendars, and usage records. Its entertainment solution supports equipment kits, missing-item reminders, and multiple locations. [Equipment checkout features](https://www.cheqroom.com/features/equipment-checkout-software/); [Entertainment solution](https://www.cheqroom.com/solutions/entertainment/) | Directly relevant to this project scenario and serves as the main functional reference. Its coverage is broad; the configuration, training, and features needed by a single small team still require hands-on validation. GearFlow plans to organize its interface around project requests, item-level approval, and inspection instead of pursuing complete enterprise asset operations. |
| **Snipe-IT** | Open-source asset management software supporting asset models, check-out/check-in, history, custom fields, and permission management. [Official product information](https://snipeitapp.com/product) | Its publicly documented functions mainly focus on general asset management. Its fit for filming requirements, equipment preparation, project-level responsibility, and item-level inspection requires further validation; the team should not conclude from public information that it lacks reservations or kits. GearFlow plans to provide preset media-equipment attributes and a filming-list preparation workflow. |
| **Excel / shared spreadsheets and group chats** | Can record equipment and lending through a combination of asset lists, request forms, and messages; flexible and easy to start using. | Serves as the baseline for the manual process. Without additional scripts and permission rules, schedule checking, approval, and attachment association depend on manual maintenance. Actual omissions, duplicate records, and communication time must be validated through research with target teams. |

### 4.2 GearFlow Positioning and Features to Validate

Equipment reservations, unique numbering, lending records, and kit preparation already exist in mature products and cannot be treated as unique innovations of this project. GearFlow's proposed differentiation lies in the following combination of functions and workflow:

1. **Designed for a single small media team**: Use the filming project as the entry point, bringing members, the Equipment Lead, dates, and equipment details together to reduce cross-checking across multiple spreadsheets and chat records.
2. **Item-level processing and handover evidence**: Support partial approval, staged returns, and item-level inspection. Physical checking by the administrator is supplemented by general storage records, such as a photo or location description, and close-up evidence of abnormal damage. Responsibility can remain pending when it is unclear.
3. **From filming description to equipment list**: AI generates an editable draft from the filming scenario and the team's equipment data. The Equipment Lead confirms it before instance matching and schedule validation, helping identify omissions during preparation.
4. **Clear separation between human decisions and system validation**: People make key decisions, while schedule conflicts, permissions, and status rules are enforced by the system. AI suggestions are clearly separated from formal requests.

These are differentiation goals and have not yet been proven superior to existing products. During the requirements stage, the team plans to interview at least one equipment manager and two borrowers, using real or anonymized cases to verify request, partial approval, handover, and equipment preparation workflows. Feedback will be incorporated into the SRS.

---

## 5. Technology Stack

### 5.1 Architecture and Technology Selection

| Layer | Selection |
| :--- | :--- |
| **Frontend** | Vue |
| **Backend** | Spring Boot |
| **Database** | MySQL (relational database) |
| **Image storage** | Used to store initial close-up asset photos, general storage photos from check-in/check-out, and close-up evidence of abnormal damage |
| **AI service** | An existing large language model API to generate equipment and accessory suggestions; provider and model to be selected |
| **Equipment identification** | The system automatically generates a unique equipment number, using the format `category abbreviation-4 digit sequence`, such as `CAM-0001`; manual entry or selection from a list is also supported |

> [!NOTE]
> A relational database is selected because the system contains clearly related data involving users, projects, equipment types, equipment instances, request records, approval records, and return inspection records. The current focus is system analysis and design; specific deployment details will be decided later.

### 5.2 Equipment Identification and Automatic Numbering

When equipment is registered, the system generates a permanent unique asset number, such as `CAM-0001`. The number is bound to the physical equipment, cannot be modified or reassigned, and remains associated with its history after the equipment is retired. The manufacturer's serial number (SN) is recorded as an independent verification field. The category abbreviation table, numbering process, and exception handling rules will be specified in the SRS.

---

## 6. Implementation Planning

### 6.1 Development Methodology

The team consists of four members and plans to use lightweight agile development in one-week iterations. A task board will be used to manage items that are pending, in progress, under review, and completed. Each task will have a clear owner, acceptance criteria, and dependencies. The team will hold a planning and review meeting each week, report blockers through the group chat, demonstrate results at the end of each iteration, and review deviations from the plan.

Implementation priorities are equipment records and account permissions, project requests and conflict validation, approval and handover inspection, AI equipment-list suggestions, and dashboard and experience improvements. The team will first establish the end-to-end lending and return workflow, then add supporting functions. A task is complete only when the implementation or document has been delivered, acceptance criteria have passed, another member has completed a review, and the related requirements have been updated. When agent-assisted development is used, generated results must still be reviewed and validated by people.

### 6.2 Team Organization and Responsibilities

The following four-person division of responsibilities is proposed. Members A-D will be mapped to actual names after team confirmation. Each member is responsible for both documentation and development work, while testing and review are shared by the whole team.

| Member | Main responsibility | Requirements-stage deliverables | Later design and implementation focus |
| :--- | :--- | :--- | :--- |
| **Member A** | Requirements coordination and project management | Research, scope and business rules, strategic analysis, roadmap, and document integration | Account and role permissions, project members and Equipment Lead management, task-board maintenance, and revision records |
| **Member B** | Frontend and interaction design | At least four interface prototypes, interaction descriptions, and usability requirements | Vue pages, equipment selection, request and approval interfaces, and mobile handover operations |
| **Member C** | Core backend and data design | Domain model, request and approval use cases, reservation and status rules | Equipment records, lending details, conflict validation, approval, and transactional consistency |
| **Member D** | AI integration, inspection workflow, and quality validation | AI workflow and metrics, check-in/check-out and inspection use cases, and test scenarios | AI service integration, return inspection and photo records, integration testing, and demonstration data |

A and C will jointly review the business model, while B and D will jointly review suggestion confirmation and return interactions. Cross-review will be arranged so that no core module is understood by only one person. Responsibilities may be adjusted during iteration meetings according to the actual workload. This section describes planned responsibilities and does not represent completed contributions or fixed contribution percentages.

### 6.3 Collaboration Toolchain

| Purpose | Planned tool and usage |
| :--- | :--- |
| Code and document version control | The existing [GitHub GearFlow repository](https://github.com/Lrem1112/GearFlow); create branches by task and merge after Pull Request review |
| Requirements and task tracking | GitHub Issues and Projects; record owners, priorities, acceptance criteria, and milestones |
| Modeling | diagrams.net (draw.io) for use-case diagrams, activity diagrams, and domain models; save editable source files and exported diagrams. Mermaid may be used for drafting state diagrams |
| Interface prototyping | Figma for interfaces and interaction prototypes; store submission screenshots and brief descriptions in the repository |
| Daily communication | Team instant-messaging group; record important business decisions in Issues or documents instead of leaving them only in chat |
| Validation and delivery | Backend and frontend automated tests, interface checks, and manual workflow demonstrations; Canvas for course-material submission |

The GitHub repository already exists. The remaining tools are planned tools, and the team will verify actual usage and AI-tool records before submission.

### 6.4 Preliminary Schedule and Milestones

| Time / stage | Planned work | Milestone and deliverable |
| :--- | :--- | :--- |
| **2026/10/10-10/11** | Review scope, competitors, four-person responsibilities, plan, and risks; complete team identity, professional-growth, and AI-reflection information | Submission-ready project proposal; placeholders cleared from the submission version |
| **By 2026/10/12, 13:30** | Final review and Canvas submission; volunteers prepare a demonstration according to the class arrangement | Ideation submission completed; classroom or written feedback collected |
| **2026/10/12-10/15** | Incorporate feedback, conduct user interviews, and finalize reservation and permission rules | Updated scope and requirements list, interview summary, and strategic analysis |
| **2026/10/16-10/19** | Complete the use-case diagram, at least five detailed use cases, the main business process diagram, and prototypes | Initial SRS models, with at least four interfaces and descriptions |
| **2026/10/20-10/22** | Complete non-functional requirements, references, and contribution statement; cross-check consistency among diagrams, text, and rules | Candidate SRS, modeling source files, and submission checklist |
| **By 2026/10/23, 19:00** | Final revision and Canvas submission | Formal SRS submission and modeling files |
| **Weeks 1-2 after Part II is released (tentative)** | Improve architecture, data, and API design according to instructor requirements; validate the AI API, image upload, and concurrent conflict handling | Design deliverables and key technical validation records |
| **Weeks 1-2 of implementation (tentative)** | Implement asset records, permissions, project requests, and approval | Demonstrable request and approval workflow |
| **Weeks 3-4 of implementation (tentative)** | Implement check-out, independent return, inspection, and AI suggestion confirmation | Demonstrable complete MVP |
| **Week 5 of implementation (tentative)** | Conduct integration validation, user trials, defect fixing, and deployment demonstration | Validated system and later-course deliverables |

The first two submission dates are based on the assignment requirements. Later course deadlines have not yet been released, so the relative weeks are preliminary estimates. The scope and schedule will be adjusted after the requirements for Parts II and III are announced. Core workflows, concurrency consistency, and security validation take priority. If progress is insufficient, dashboard statistics and interface decoration will be reduced first, while the committed lightweight AI function will be retained.

---

## 7. Risks & Challenges

### 7.1 Technical Risks

| Risk | Possible impact | Planned mitigation |
| :--- | :--- | :--- |
| **Overlapping reservations caused by concurrent requests and approvals** | The page shows equipment as available, but another request occupies it during submission | Recheck valid reservations on the backend during both submission and approval; use transaction and consistency controls; test two requests competing for the same equipment at the same time |
| **Inconsistent state caused by partial approval and item-level returns** | A project ends while equipment remains unreturned, or cancellation incorrectly releases another reservation | Separate project, lending-detail, and physical-equipment states; define preconditions and postconditions for each action; cover partial approval, changes, cancellation, and early return |
| **Cross-project privilege escalation or accidental record deletion** | A non-responsible person modifies a request, or historical and inspection evidence is lost | Validate both system role and project identity on the server; retain key operation logs; deactivate or archive assets with business history, and preserve the history of revised damage records |
| **Failure of mobile photography or image upload** | Inspection cannot be submitted or attachments are lost | Keep the workflow lightweight: require only one general storage photo or location description during routine check-in/check-out, and use close-up photos only for abnormal damage; support camera capture, file compression, retry, and association after successful upload; validate file types and access permissions |
| **AI recommendations omit items, invent equipment, or contain compatibility errors** | The list is unsuitable for the actual filming task | Send only necessary equipment-record information, validate returned equipment types, clearly label suggestions as pending confirmation, use manually labeled scenarios for evaluation, and require people to verify compatibility |
| **AI service timeout, cost, or privacy problems** | Long waiting time, budget overruns, or irrelevant data being sent | Set timeouts, call limits, and cost records; send only necessary information; keep keys on the server; provide manual list preparation when the service fails; conduct small-scale service selection validation first |
| **Inconsistent interpretation of frontend and backend interfaces** | Integration is delayed or approval results are displayed incorrectly | Agree on statuses, fields, and error responses early; use shared example data; demonstrate the end-to-end workflow every iteration instead of delaying integration until the end |

### 7.2 Team Organization and Management Risks

| Risk | Possible impact | Planned mitigation |
| :--- | :--- | :--- |
| **Continuous scope expansion** | Four members may not be able to complete the project within the course schedule | Use the MVP list in this proposal as the scope baseline; place new requests in the later backlog; evaluate necessity, workload, and milestone impact whenever scope changes |
| **Uneven workload and dependence on one person** | One module blocks the whole project | Split work into reviewable deliverables, check workload weekly, and assign another member to review and prepare to take over each core module |
| **Course or personal schedule conflicts** | Delays and concentrated last-minute work before submission | Confirm available time each week, report blockers early, arrange cross-review time before submission, and reassign tasks according to dependencies |
| **Difficulty reaching real users** | Pain points and workflows remain assumptions | Contact media-team administrators and borrowers early; if interviews are temporarily unavailable, use anonymized case walkthroughs and document the evidence limitations |
| **Business rules and feedback are not synchronized** | The proposal, SRS, prototypes, and implementation contradict one another | Record decisions and evidence in Issues, review related diagrams and text when versions change, and reconcile proposal feedback and rule changes before submitting the SRS |
| **Over-reliance on AI-generated content** | Inaccurate requirements, designs, or code enter the deliverables | Use task acceptance, cross-review, and actual execution validation; retain prompt and manual-edit records, and complete the AI-use reflection based on actual team practice |

---

## 8. Professional Growth

This project combines requirements analysis, business modeling, interaction design, backend rule design, AI integration, and quality validation in one end-to-end workflow. Team members are expected not only to complete their assigned modules, but also to understand other modules through cross-review, building practical engineering experience from problem identification and requirements definition to design validation.

| Team role | Professional capability development | Technical and engineering experience to retain |
| :--- | :--- | :--- |
| Requirements coordination and project management | Improve interview preparation, problem definition, scope control, requirements prioritization, and document integration; learn to turn vague business pain points into verifiable requirements and acceptance criteria | Establish a project scope baseline, requirements list, decision records, risk register, and iteration plan; develop cross-role communication and project collaboration experience |
| Frontend and interaction design | Improve the ability to design workflows for real working scenarios, especially equipment requests, conflict warnings, approval confirmation, mobile handover, and abnormal feedback | Build experience with Vue page structures, responsive interfaces, status feedback, form validation, and prototyping, and learn to turn prototypes into usable pages |
| Core backend and data design | Deepen understanding of domain modeling, permission boundaries, reservation conflicts, approval statuses, and concurrency consistency; practice translating business rules into clear preconditions, state transitions, and server-side validation | Retain experience with domain models for users, projects, equipment types, equipment instances, request details, approval records, and inspection records, together with transaction control, historical traceability, and API design |
| AI integration, inspection workflow, and quality validation | Improve the ability to call external AI services in a structured way, design exception handling, and define test scenarios; understand the boundary between human confirmation and system assistance so that model suggestions are not treated as business decisions | Retain experience with an AI adapter layer, structured-output validation, call-cost and response-time records, inspection workflows, photo evidence, and end-to-end testing |

For all members, GearFlow also provides three shared benefits. First, the team learns to distinguish verified facts, design assumptions, and targets that still require validation when information is uncertain. Second, the team practices a traceable collaboration process using Git, Issues, Pull Requests, and document review. Third, through cross-review and user testing, the team improves its ability to explain design trade-offs, identify risks, and iterate based on feedback. After completion, requirements documents, prototypes, modeling source files, test records, and version history will serve as reusable learning outcomes rather than treating the final demonstration as the only project result.

---

## 9. AI Considerations & Reflection

### 9.1 Definition of the AI / Agent Role in the System

- **In the business system**: The MVP includes lightweight AI recommendations for equipment and accessories. Based on the filming description entered by the Equipment Lead and equipment-type information, AI generates a draft list and omission warnings. The Equipment Lead reviews each item before adding it to the request. Actual instance recommendations and schedule conflict validation are performed by deterministic rules, while approval, physical handover, and inspection are confirmed by authorized personnel.
- **In development**: In later stages, the team plans to use an agent-assisted development approach to build the solution.

#### AI Input, Output, and Human Confirmation Flow

The Equipment Lead enters a filming description -> the system provides equipment-type and accessory information -> AI generates suggestions and purpose explanations -> the Equipment Lead reviews, edits, and confirms them -> the suggestions are added to the equipment list -> the system matches actual instances and validates the schedule -> the request is submitted for human approval if no conflict exists.

AI reads only the current filming requirements and the necessary equipment-type information. It has no permission to approve requests, perform check-out, inspect returns, or dispose of equipment. Model results are not authoritative judgments about inventory availability or equipment compatibility. Suggestions must correspond to equipment types in the asset records, and actual compatibility must still be checked by the Equipment Lead or administrator.

#### AI Quality, Cost, and Exception Handling

- **Validation**: Use typical filming scenarios and ask people familiar with the equipment to check suitability, missing accessories, and incompatible combinations. The detailed test set and acceptance metrics will be defined in the SRS.
- **Response and cost**: Record generation time, call volume, and per-call cost. The SRS will define acceptable response time, cost budget, and usage limits.
- **Privacy**: Send only the filming description and equipment-type information necessary for recommendations. Do not send member accounts or damage-responsibility records that are irrelevant to the task. The interface will remind users not to enter unnecessary personal or confidential information.
- **Failure handling**: If the model times out, becomes unavailable, or returns an invalid format, prompt the user to retry or select equipment manually. The lending workflow must remain usable.

#### AI Service Selection and Preliminary Acceptance Targets

The team plans to use a hosted large language model API that supports Chinese understanding and structured output, accessed through a backend adapter rather than through in-house model training. During the design stage, candidate services will be compared using the same set of filming scenarios, focusing on quality, response time, cost, and data-processing terms. The provider and model will then be selected and its version recorded. The proposal does not describe an untested service as already adopted.

The values below are planned targets for technical validation, not measured results or supplier quotations:

| Item | Preliminary target and validation method |
| :--- | :--- |
| **Recommendation quality** | Build at least 20 scenarios covering interviews, indoor short films, event recording, and insufficient-information cases. Manually list the necessary equipment and accessories in advance. Target an overall coverage rate of at least 90% for necessary items |
| **Type validity** | Validate returned types against the asset records. Non-existent types must not enter a formal request. Suggestions that cannot be matched must be shown to a person for handling and must not be silently replaced |
| **Compatibility and confirmation** | Record and analyze unsuitable or incompatible suggestions. All suggestions require human confirmation, and AI cannot bypass schedule or permission validation |
| **Response time** | Under the agreed network and model configuration, test at least 20 requests. Target a P95 completion time of no more than 15 seconds. After a 20-second timeout for a single request, show a failure message and a manual continuation option |
| **Call cost** | Calculate cost from recorded input/output usage and the selected service rate. Target an average model cost of no more than RMB 0.10 per successful recommendation, with a preliminary total budget of RMB 100 for development and demonstration. Failed and retried calls are included; this is not the total project cost |
| **Usage limits** | Initially set a limit of no more than 20 model calls per account per day, counting failed retries. Stop new calls after the daily quota or total budget is reached, while allowing manual equipment selection to continue |
| **Data processing** | Send only the current requirements and necessary equipment-type information. Do not expose model keys to the browser or commit them to the repository. During service selection, check data retention, training-use, and deletion terms and record the actual agreement |

If technical validation shows that the targets cannot be met, the team will explain why and adjust the targets, model configuration, or input size in the SRS. The team will not claim that AI can reliably judge all equipment compatibility without validation.

### 9.2 AI Tools Reflection

At this stage, AI is treated as a tool for requirements organization and document collaboration, not as an automatic author that replaces team judgment. The AI assistance used so far includes checking the repository for pending items, identifying gaps in the project proposal, helping organize chapter structure and wording, and updating identity information after the team supplied the real details. AI-generated or AI-edited content is reviewed by team members against the project scope, role definitions, business rules, and course requirements. The equipment-recommendation function inside the system is still a product capability to be developed and should not be confused with the document assistance used at this stage.

| Reflection item | Record for this stage |
| :--- | :--- |
| AI toolchain | Codex was used for project-topic analysis, preliminary research, drafting the overall report structure, writing chapter details, document checking, TODO identification, and Markdown table correction. The Git repository was used to store the final document, and the change scope was checked through diff review |
| Main investment | Based on a team-level estimate, Codex-assisted topic selection, research, framework drafting, and content editing required approximately 20 person-hours. Team discussion, reading, checking, rewriting, and integration required approximately 24 person-hours, for a total of about 44 person-hours. Total token usage is estimated at approximately 160,000 tokens, including about 100,000 input tokens and 60,000 output tokens. This is an approximate estimate based on conversation rounds, document length, and work records, not an exact platform-exported bill |
| Tool advantages | Quickly scans long documents, locates omissions, provides structured drafts, and helps unify terminology, headings, and table formatting. It is particularly useful for repetitive checks and organizing written content |
| Tool limitations | It may turn assumptions into facts, miss contextual constraints, or produce content that is formally correct but semantically inaccurate. It cannot replace user interviews, domain-expert judgment, code execution, or actual testing |
| Validation method | Manually review the project scope, role permissions, approval rules, and inspection rules section by section; keep terminology consistent with the existing proposal and SRS; check for unverified competitor functions, model capabilities, or user conclusions; use Git diff to confirm that changes are limited to the target sections and scan for remaining TODOs |
| Human optimization | After Codex generated preliminary function proposals, the team discussed, questioned, and revised them using real usage scenarios, focusing on operational burden, responsibility evidence, and the boundary of human confirmation. For example, when discussing whether every equipment item should be photographed during check-in/check-out, the team adjusted the proposal to better fit the administrator's on-site inspection workflow and updated the related function descriptions, scope boundaries, and acceptance rules. This shows that AI output was used only as a design draft, while the final details were confirmed by the team according to the business scenario and course requirements |

During later development, the team will continue recording the date, tool or model, task purpose, input scope, output, manual edits, validation method, call volume, and related work for each AI use. When handling sensitive information such as member details, account information, API keys, or equipment-damage responsibility records, the team will send only the minimum information necessary for the task and retain final responsibility for checking the output. If the AI service is unavailable, times out, exceeds its budget, or produces output that fails format or business validation, the system must retain a manual equipment-list workflow so that AI calls do not become a single point of failure for the core lending and return process.
