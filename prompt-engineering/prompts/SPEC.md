# Team API keys for the Changelog API

## 1. Introduction

### 1.1 Purpose
Everything published in the changelog appears on our website at once. Only team members may change it, every
change must be traceable to a person, and when someone leaves the team their access must end at once, without a
redeploy.

### 1.2 Scope
- A personal API key for each team member, issued and revoked from the command line.
- A valid key on every write endpoint.
- Recording who created and who published each entry.

### 1.3 Out of scope
User accounts and passwords, roles or different permissions per team member, listing drafts, rate limiting, and any
change to the public read endpoints.

### 1.4 Definitions
- **Team member**: a person allowed to write to the changelog, identified by a unique name such as `alice`.
- **API key**: a secret string that belongs to exactly one team member and is either active or revoked.
- **Write endpoint**: `POST /entries`, `PATCH /entries/{id}`, `POST /entries/{id}/publish`, `DELETE /entries/{id}`.
- **Public endpoint**: `GET /health`, `GET /entries`, `GET /entries/{id}`.

## 2. Overall description

### 2.1 Users
- Team members, who write and publish entries through the API.
- The maintainer, who issues and revokes keys on the server.
- The website widget and anyone else, who read published entries without a key.

### 2.2 Context
A change to the existing Changelog API. Keys live in the same SQLite database as the entries.

### 2.3 Assumptions
- A-01: The maintainer has shell access to the server and its database.
- A-02: Clients send requests over HTTPS; transport security is handled outside the application.

### 2.4 Constraints
- C-01: No new dependencies; the Python standard library covers key generation and hashing.
- C-02: The code follows the existing structure: router → service → repository, plain `sqlite3`, errors through
  `AppError` and the existing error format.
- C-03: `uv run ruff check` and `uv run ruff format --check` pass.

## 3. Requirements

### 3.1 Functional

- **FR-01**: When the maintainer runs `changelog-keys create <name>`, the system shall create an active key for that
  team member and print it once.
- **FR-02**: If `<name>` already has an active key, then the system shall refuse to create another one and say why.
- **FR-03**: When the maintainer runs `changelog-keys revoke <name>`, the system shall revoke that team member's
  active key.
- **FR-04**: When the maintainer runs `changelog-keys list`, the system shall print each key's team member, creation
  date and revocation date, without the key itself.
- **FR-05**: When a request to a write endpoint carries an active key, the system shall process it as before.
- **FR-06**: If a request to a write endpoint carries no key, an unknown key or a revoked key, then the system shall
  reject it with 401 and change nothing.
- **FR-07**: When an entry is created, the system shall record the creating team member as `created_by`.
- **FR-08**: When an entry is published, the system shall record the publishing team member as `published_by`.
- **FR-09**: The system shall serve the public endpoints without a key, with the same responses as before.

### 3.2 External interfaces

**HTTP**
- **IF-01**: Clients shall send the key as `Authorization: Bearer <key>`.
- **IF-02**: If a request is rejected under FR-06, then the system shall answer
  `{"error": {"code": "unauthorized", "message": "Missing or invalid API key"}}`, the same for all three causes.
- **IF-03**: Responses of write endpoints shall include `created_by` and `published_by` (`null` until published).
- **IF-04**: Responses of public endpoints shall not include `created_by` or `published_by`.

**Command line**
- **IF-05**: The system shall install a `changelog-keys` command with the subcommands `create`, `revoke` and `list`,
  using the database from `CHANGELOG_DB`.
- **IF-06**: The system shall generate keys as `chl_` followed by 32 random bytes in URL-safe base64.

### 3.3 Non-functional

- **NF-01** (security): The system shall store only a SHA-256 hash of each key, and shall never log a key or print it
  after creation.
- **NF-02** (security): When a key is revoked, the system shall reject it from the next request on, without a restart.
- **NF-03** (compatibility): The existing tests shall keep their assertions; tests of write endpoints may only add a
  key to their requests.

### 3.4 Domain model

```mermaid
classDiagram
    direction LR
    TeamMember "1" -- "0..*" ApiKey : holds
    TeamMember "0..1" -- "0..*" Entry : created
    TeamMember "0..1" -- "0..*" Entry : published
    class ApiKey {
        key_hash
        created_at
        revoked_at
    }
    class Entry {
        created_by
        published_by
    }
```

- **DM-01**: Each key shall belong to exactly one team member.
- **DM-02**: Each team member shall have at most one active key.
- **DM-03**: `created_by` and `published_by` shall store the team member's name, so they stay readable after the key
  is revoked.
- **DM-04**: Entries created before this change shall keep `created_by` and `published_by` as `null`.

## 4. Verification

One scenario per requirement. Constraints C-01 to C-03 are checked by code review and by running the tools.

```gherkin
Feature: Team API keys

  Background:
    Given an empty database

  Scenario: FR-01 Create a key
    When the maintainer runs "changelog-keys create alice"
    Then a key starting with "chl_" is printed
    And it is accepted on "POST /entries"

  Scenario: FR-02 One active key per team member
    Given alice has an active key
    When the maintainer runs "changelog-keys create alice"
    Then no key is created
    And the command says that alice already has an active key

  Scenario: FR-03 Revoke a key
    Given alice has an active key
    When the maintainer runs "changelog-keys revoke alice"
    Then her key is rejected on "POST /entries"

  Scenario: FR-04 List keys
    Given alice has a revoked key and bob an active key
    When the maintainer runs "changelog-keys list"
    Then it shows alice with a revocation date and bob without one
    And no key appears in the output

  Scenario: FR-05 Writes with an active key
    Given alice has an active key
    When she creates, edits, publishes and deletes an entry with it
    Then each request succeeds as before

  Scenario: FR-06 Writes without a valid key
    Given a draft exists
    When a client calls each write endpoint with no key, with an unknown key and with a revoked key
    Then each call is answered with 401
    And the draft is unchanged

  Scenario: FR-07 Creator is recorded
    When alice creates an entry
    Then its "created_by" is "alice"

  Scenario: FR-08 Publisher is recorded
    Given alice created a draft
    When bob publishes it
    Then its "created_by" is "alice" and its "published_by" is "bob"

  Scenario: FR-09 Public reads
    Given a published entry
    When a client without a key calls each public endpoint
    Then each call succeeds with the same response as before the change

  Scenario: IF-01 Bearer header
    Given alice has an active key
    When she sends it in an "X-API-Key" header instead of "Authorization: Bearer"
    Then the call is answered with 401

  Scenario: IF-02 One error for all causes
    When a client calls "POST /entries" with no key, an unknown key and a revoked key
    Then all three responses have the same body

  Scenario: IF-03 Write responses show the team members
    Given alice has an active key
    When she creates a draft
    Then the response has "created_by" "alice" and "published_by" null

  Scenario: IF-04 Public responses hide the team members
    Given a published entry
    When a client calls "GET /entries" and "GET /entries/{id}"
    Then neither response contains "created_by" or "published_by"

  Scenario: IF-05 Command uses the configured database
    Given CHANGELOG_DB points to a database file
    When the maintainer runs "changelog-keys create alice"
    Then the key is stored in that file

  Scenario: IF-06 Key format
    When the maintainer creates a key
    Then it is "chl_" followed by 43 URL-safe base64 characters

  Scenario: NF-01 No plain keys at rest
    Given alice has an active key
    Then the database contains its SHA-256 hash and not the key itself
    And "changelog-keys list" does not print it

  Scenario: NF-02 Revocation without restart
    Given the API is running and alice has an active key
    When the maintainer revokes it
    Then her next request is answered with 401

  Scenario: NF-03 Existing tests
    When the existing tests are run with a key added to their write requests
    Then they all pass

  Scenario: DM-01 A key acts for its own team member
    Given alice and bob each have an active key
    When bob creates an entry with his key
    Then its "created_by" is "bob"

  Scenario: DM-02 One active key
    Given alice had a key that was revoked
    When the maintainer creates a new key for alice
    Then alice has exactly one active key

  Scenario: DM-03 Names outlive keys
    Given alice created an entry and her key was revoked
    Then the entry's "created_by" is still "alice"

  Scenario: DM-04 Existing entries
    Given an entry that existed before the change
    Then its "created_by" and "published_by" are null
```
