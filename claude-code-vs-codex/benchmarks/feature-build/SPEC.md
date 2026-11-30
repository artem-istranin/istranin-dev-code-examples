# Personal To-dos for Rocket.Chat

## 1. Introduction

### 1.1 Purpose
In a busy workspace, messages that need an answer or a follow-up get buried in the history. This feature lets each
user turn a message into a to-do and work through one private list across all rooms, as Slack's To-dos do.

### 1.2 Scope
- Adding messages to a personal to-do list, and removing them.
- To-dos without a message.
- A To-dos page to complete, reopen, remove, sort and filter to-dos.
- Live updates in all of the user's open windows.
- A REST API for all of the above.

### 1.3 Out of scope
Reminders, due dates, sharing or assigning to-dos, manual reordering, and the mobile and desktop apps.

### 1.4 Definitions
- **To-do**: one item in one user's private list. It either refers to one message (*message to-do*) or has its own
  title (*own to-do*), and is either open or completed.
- **Owner**: the user a to-do belongs to.
- **Readable message**: a message in a room the user may currently read, under Rocket.Chat's existing rules.

## 2. Overall description

### 2.1 Users
Every logged-in user, for their own to-dos only. Administrators have no extra access to other users' to-dos.

### 2.2 Context
A new part of the Rocket.Chat server and web client that reuses the existing login, permissions, room membership and
messages.

### 2.3 Assumptions
- A-01: To-dos are kept until their owner removes them; completed to-dos are not cleaned up automatically.

### 2.4 Constraints
- C-01: The implementation follows the repository's conventions in `CLAUDE.md` and `docs/`.
- C-02: All new interface text is translatable, following the project's translation conventions.
- C-03: Existing behaviour and APIs stay unchanged.

## 3. Requirements

### 3.1 Functional

- **FR-01**: When a user chooses **Add to to-dos** in a readable message's action menu, the system shall add that message to the user's to-dos as an open to-do.
- **FR-02**: While a message is in the user's to-dos, the system shall show **Remove from to-dos** instead of **Add to to-dos** in its action menu.
- **FR-03**: While a message is in the user's to-dos, the system shall show a to-do marker on the message to that user only.
- **FR-04**: When a user chooses **Remove from to-dos** on a message, the system shall remove that message's to-do.
- **FR-05**: If a user adds a message that is already in their to-dos, then the system shall reject it and keep the existing to-do.
- **FR-06**: If a user adds a message that is not readable to them, then the system shall reject it.
- **FR-07**: The system shall show a **To-dos** button in the top navigation bar that opens the **To-dos** page and shows the owner's number of open to-dos.
- **FR-08**: The system shall list the owner's to-dos on the To-dos page in two sections, **In progress** and **Completed**, each with its count.
- **FR-09**: The system shall show each message to-do with the message's current text (shortened), its author, its room and its date.
- **FR-10**: When the owner clicks a message to-do, the system shall open the message's room, thread or direct message at that message.
- **FR-11**: When the owner chooses **Mark complete** on an open to-do, the system shall mark it completed.
- **FR-12**: When the owner chooses **Mark incomplete** on a completed to-do, the system shall mark it open.
- **FR-13**: When the owner chooses **Remove** on a to-do, the system shall remove it.
- **FR-14**: When the owner chooses **Add to-do** and enters a **Title**, the system shall create an open own to-do with that title.
- **FR-15**: When the owner edits an own to-do's title, the system shall save the new title.
- **FR-16**: If a title is empty or longer than 200 characters, then the system shall not save it and shall say why.
- **FR-17**: The system shall sort the To-dos page by date added, newest first, by default.
- **FR-18**: When the owner chooses **Sort** by message date, the system shall order message to-dos by their message's date, newest first, with own to-dos last.
- **FR-19**: When the owner chooses **Filter** by a room, the system shall list only that room's message to-dos.
- **FR-20**: When a message is edited, the system shall show its current text in its to-dos.
- **FR-21**: If a message is deleted, then the system shall keep its to-dos and show **Message deleted** instead of its content.
- **FR-22**: If the owner can no longer read a message's room, then the system shall keep the to-do and show **No access** without the message's text, author or room name.
- **FR-23**: When a to-do is added, changed or removed, the system shall update all of the owner's open windows without reloading.

### 3.2 External interfaces

**User interface**
- **IF-01**: The system shall use exactly these labels: **Add to to-dos**, **Remove from to-dos**, **To-dos**, **In progress**, **Completed**, **Mark complete**, **Mark incomplete**, **Remove**, **Add to-do**, **Title**, **Sort**, **Filter**, **Message deleted**, **No access**.

**REST API**: all endpoints require login and act only on the caller's own to-dos.
- **IF-02**: When a client calls `POST /api/v1/todos.create` with either `mid` (a message id) or `title`, the system shall create the to-do and return `{ todo }`.
- **IF-03**: When a client calls `GET /api/v1/todos.list`, the system shall return `{ todos, openCount, count, offset, total }`, accepting the optional parameters `status` (`open` \| `completed` \| `all`, default `all`), `rid`, `sort` (`added`, default, \| `messageDate`) and the usual `count` and `offset`, where `openCount` counts all of the caller's open to-dos regardless of filters and paging.
- **IF-04**: When a client calls `POST /api/v1/todos.update` with `todoId` and `completed` and/or `title`, the system shall apply the change and return `{ todo }`.
- **IF-05**: When a client calls `POST /api/v1/todos.delete` with `todoId`, the system shall delete the to-do and return `{ success: true }`.
- **IF-06**: The system shall return a to-do as an object with `_id`, `title` (`null` for message to-dos), `completed`, `completedAt` (`null` while open), `createdAt` and `message` (`null` for own to-dos), where `message` has `_id`, `rid`, `roomName` (`null` when `noAccess`) and `status` (`available` \| `deleted` \| `noAccess`), plus `msg`, `u` (`{ _id, username }`) and `ts` only when `status` is `available`.
- **IF-07**: If the input is invalid (neither or both of `mid` and `title`, an empty or over-long `title`, a `title` on a message to-do, or a message already in the caller's to-dos), then the system shall answer 400.
- **IF-08**: If the caller cannot read the message given as `mid`, then the system shall answer 403.
- **IF-09**: If the to-do or message does not exist, or the to-do belongs to another user, then the system shall answer 404.

### 3.3 Non-functional

- **NF-01** (privacy): The system shall not reveal a user's to-dos, or their number, to any other user, including administrators.
- **NF-02** (performance): When the owner opens a To-dos page of 500 to-dos, the system shall show it within 1 second.
- **NF-03** (responsiveness): When a to-do changes, the system shall show the change in the owner's other open windows within 2 seconds.
- **NF-04** (compatibility): The system shall pass all of the project's existing automated tests.

### 3.4 Domain model

```mermaid
classDiagram
    direction LR
    User "1" -- "0..*" ToDo : owns
    ToDo "0..*" --> "0..1" Message : refers to
    Message "0..*" --> "1" Room : posted in
    User "0..*" -- "0..*" Room : may read
    class ToDo {
        completed
        completedAt
        createdAt
        title (own to-dos only)
    }
    class Message {
        text
        author
        date
    }
```

- **DM-01**: Each to-do shall belong to exactly one owner.
- **DM-02**: Each to-do shall either refer to one message or have a title, never both and never neither.
- **DM-03**: The system shall keep at most one to-do per message per owner.
- **DM-04**: The system shall read a message's text, author, date and room from the message itself, without copying them into the to-do.
- **DM-05**: If a message, its room or the owner's access to the room goes away, then the system shall keep the to-do.

## 4. Verification

One scenario per requirement. Constraints C-01 to C-03 are checked by code review.

```gherkin
Feature: Personal to-dos

  Background:
    Given Maria and Kenji are members of #engineering
    And Kenji has written "Can you post the summary when Berlin wakes up?" in #engineering

  Scenario: FR-01 Add a message to the to-dos
    When Maria chooses "Add to to-dos" on Kenji's message
    Then Kenji's message is listed under "In progress" on Maria's To-dos page

  Scenario: FR-02 The action menu offers removal
    Given Kenji's message is in Maria's to-dos
    When Maria opens the message's action menu
    Then it offers "Remove from to-dos" and not "Add to to-dos"

  Scenario: FR-03 The marker is private
    Given Kenji's message is in Maria's to-dos
    Then Maria sees a to-do marker on the message
    And Kenji does not

  Scenario: FR-04 Remove from the message
    Given Kenji's message is in Maria's to-dos
    When Maria chooses "Remove from to-dos" on it
    Then it is no longer on her To-dos page

  Scenario: FR-05 No duplicates
    Given Kenji's message is in Maria's to-dos
    When Maria adds it again
    Then it is rejected and she still has exactly one to-do for it

  Scenario: FR-06 Only readable messages
    Given a private room that Maria is not a member of
    When Maria adds one of its messages
    Then it is rejected

  Scenario: FR-07 To-dos button
    Given Maria has 2 open and 1 completed to-dos
    Then the "To-dos" button in the top navigation bar shows 2
    When she clicks it
    Then the To-dos page opens

  Scenario: FR-08 Two sections with counts
    Given Maria has 2 open and 1 completed to-dos
    When she opens the To-dos page
    Then "In progress" shows 2 to-dos and "Completed" shows 1

  Scenario: FR-09 Message details
    Given Kenji's message is in Maria's to-dos
    When she opens the To-dos page
    Then the to-do shows the message text, author Kenji, room #engineering and the message's date

  Scenario: FR-10 Jump to the message
    Given a message in a thread of #engineering is in Maria's to-dos
    When she clicks it on the To-dos page
    Then the thread opens at that message

  Scenario: FR-11 Mark complete
    Given Kenji's message is an open to-do of Maria's
    When she chooses "Mark complete"
    Then it is listed under "Completed"

  Scenario: FR-12 Mark incomplete
    Given Kenji's message is a completed to-do of Maria's
    When she chooses "Mark incomplete"
    Then it is listed under "In progress"

  Scenario: FR-13 Remove on the page
    Given Kenji's message is in Maria's to-dos
    When she chooses "Remove" on the To-dos page
    Then it is no longer listed
    And the message's action menu offers "Add to to-dos" again

  Scenario: FR-14 Own to-do
    When Maria chooses "Add to-do" and enters the title "Book the venue"
    Then "Book the venue" is listed under "In progress"

  Scenario: FR-15 Edit an own to-do's title
    Given Maria has the own to-do "Book the venue"
    When she changes its title to "Book the venue for March"
    Then it is listed as "Book the venue for March"

  Scenario: FR-16 Invalid titles
    When Maria adds a to-do with an empty title, or with a title of 201 characters
    Then it is not saved
    And the form says why

  Scenario: FR-17 Default order
    Given Maria added Kenji's message first and a message from #random second
    When she opens the To-dos page
    Then the message from #random is listed first

  Scenario: FR-18 Sort by message date
    Given Maria added a newer message from #random before Kenji's older message, and an own to-do
    When she chooses "Sort" by message date
    Then the message from #random comes first, Kenji's message second and the own to-do last

  Scenario: FR-19 Filter by room
    Given Maria has to-dos from #engineering and #random, and an own to-do
    When she chooses "Filter" by #engineering
    Then only the to-dos from #engineering are listed

  Scenario: FR-20 Edited message
    Given Kenji's message is in Maria's to-dos
    When Kenji edits it to "Please post it by 10:00"
    Then Maria's to-do shows "Please post it by 10:00"

  Scenario: FR-21 Deleted message
    Given Kenji's message is in Maria's to-dos
    When Kenji deletes it
    Then Maria's to-do is still listed and shows "Message deleted"

  Scenario: FR-22 Lost access
    Given a message from the private room #leads is in Maria's to-dos
    When Maria is removed from #leads
    Then the to-do is still listed and shows "No access"
    And it shows neither the message's text, nor its author, nor the room's name

  Scenario: FR-23 Live update
    Given Maria has the To-dos page open in two windows
    When she adds, completes or removes a to-do in one window
    Then the other window shows the change without reloading

  Scenario: IF-01 Labels
    When Maria uses the feature
    Then every label listed in IF-01 appears exactly as written

  Scenario: IF-02 Create through the API
    When Maria calls todos.create with Kenji's message id
    Then she receives the new to-do with "message.status" "available"
    When she calls todos.create with the title "Book the venue"
    Then she receives the new to-do with that title and "message" null

  Scenario: IF-03 List through the API
    Given Maria has 2 open to-dos from #engineering and 1 completed own to-do
    When she calls todos.list with status "open" and rid of #engineering, count 1
    Then she receives 1 to-do, "total" 2 and "openCount" 2

  Scenario: IF-04 Update through the API
    Given Maria has the open own to-do "Book the venue"
    When she calls todos.update with completed true and the title "Venue booked"
    Then she receives the to-do completed, with a "completedAt" date and the new title

  Scenario: IF-05 Delete through the API
    Given Maria has a to-do
    When she calls todos.delete with its id
    Then she receives success
    And todos.list no longer returns it

  Scenario: IF-06 The to-do object
    Given Maria has an own to-do, a to-do for a readable message, one for a deleted message and one from a room she left
    When she calls todos.list
    Then each to-do has exactly the fields of IF-06
    And "msg", "u" and "ts" are present only for the readable message

  Scenario: IF-07 Invalid input
    When Maria calls todos.create with neither mid nor title, with both, with an empty title, with a 201-character title, or with a message already in her to-dos
    Or she calls todos.update with a title on a message to-do
    Then each call is answered with 400

  Scenario: IF-08 Unreadable message
    Given a message from a private room that Maria is not a member of
    When she calls todos.create with its id
    Then the call is answered with 403

  Scenario: IF-09 Unknown or foreign to-do
    When Maria calls todos.update or todos.delete with an unknown id, or with the id of Kenji's to-do
    Or she calls todos.create with an unknown message id
    Then each call is answered with 404

  Scenario: NF-01 Privacy
    Given Kenji's message is in Maria's to-dos
    When Kenji, or an administrator, uses the interface and every endpoint of IF-02 to IF-05
    Then neither sees Maria's to-do or her number of to-dos
    And neither can change or delete it

  Scenario: NF-02 Performance
    Given Maria has 500 to-dos
    When she opens the To-dos page
    Then all sections are shown within 1 second

  Scenario: NF-03 Responsiveness
    Given Maria has the To-dos page open in two windows
    When she completes a to-do in one window
    Then the other window shows it as completed within 2 seconds

  Scenario: NF-04 Compatibility
    When the project's existing automated tests are run
    Then they all pass

  Scenario: DM-01 One owner
    Given Maria and Kenji each add Kenji's message to their to-dos
    Then each sees only their own to-do for it

  Scenario: DM-02 Message or title
    When a to-do is created with both a message and a title, or with neither
    Then it is rejected

  Scenario: DM-03 One to-do per message per owner
    Given Kenji's message is in Maria's to-dos
    When Maria adds it again
    Then she still has exactly one to-do for it

  Scenario: DM-04 Message data is not copied
    Given Kenji's message is in Maria's to-dos
    When Kenji edits it
    Then Maria's to-do shows the new text

  Scenario: DM-05 To-dos outlive their message
    Given to-dos for a deleted message and for a message in a room Maria left
    When she opens the To-dos page
    Then both are still listed
```
