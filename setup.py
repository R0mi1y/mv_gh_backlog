#!/usr/bin/env python3
"""
GitHub Project Migrator - Complete Migration Tool
Clones and migrates GitHub Projects v2 with all fields, assignees, and labels.
"""

import re
import requests
import time
from typing import Dict, Any, List, Optional, Tuple


class GitHubProjectMigrator:
    def __init__(self, token: str):
        self.token = token
        self.graphql_headers = {
            'Authorization': f'Bearer {token}',
            'Content-Type': 'application/json',
        }
        self.graphql_url = 'https://api.github.com/graphql'
    
    def _make_graphql_request(self, query: str, variables: Dict = None, retries: int = 3) -> Dict[str, Any]:
        """Make GraphQL request with automatic retry."""
        for attempt in range(retries):
            try:
                payload = {
                    'query': query,
                    'variables': variables or {}
                }
                response = requests.post(
                    self.graphql_url, 
                    headers=self.graphql_headers,
                    json=payload,
                    timeout=30
                )
                response.raise_for_status()
                result = response.json()
                
                if 'errors' in result:
                    if attempt < retries - 1:
                        print(f"   ⚠️  Attempt {attempt + 1} failed, retrying...")
                        time.sleep(2)
                        continue
                    else:
                        print(f"❌ GraphQL Error: {result['errors']}")
                        return {}
                    
                return result.get('data', {})
            except Exception as e:
                if attempt < retries - 1:
                    print(f"   ⚠️  Error on attempt {attempt + 1}: {e}")
                    time.sleep(2)
                    continue
                else:
                    print(f"❌ Final error: {e}")
                    return {}
        
        return {}
    
    def parse_project_url(self, url: str) -> Optional[Tuple[str, int, str]]:
        """Parse GitHub project URL to extract owner, project number, and type."""
        patterns = [
            # Organization projects: https://github.com/orgs/ORG/projects/NUMBER
            r'github\.com/orgs/([^/]+)/projects/(\d+)',
            # User projects: https://github.com/users/USER/projects/NUMBER  
            r'github\.com/users/([^/]+)/projects/(\d+)'
        ]
        
        for pattern in patterns:
            match = re.search(pattern, url)
            if match:
                owner = match.group(1)
                project_number = int(match.group(2))
                owner_type = 'organization' if '/orgs/' in url else 'user'
                return owner, project_number, owner_type
        
        return None
    
    def get_user_id(self, username: str) -> Optional[str]:
        """Get user ID by username."""
        query = """
        query($login: String!) {
          user(login: $login) {
            id
            login
          }
        }
        """
        
        result = self._make_graphql_request(query, {'login': username})
        if result and 'user' in result and result['user']:
            return result['user']['id']
        return None
    
    def get_project_info(self, owner: str, project_number: int, owner_type: str) -> Tuple[Optional[str], Dict, str]:
        """Get complete project information."""
        if owner_type == 'organization':
            query = """
            query($org: String!, $number: Int!) {
              organization(login: $org) {
                projectV2(number: $number) {
                  id
                  title
                  shortDescription
                  url
                  fields(first: 100) {
                    nodes {
                      ... on ProjectV2FieldCommon {
                        id
                        name
                        dataType
                      }
                      ... on ProjectV2SingleSelectField {
                        id
                        name
                        dataType
                        options {
                          id
                          name
                        }
                      }
                      ... on ProjectV2Field {
                        id
                        name
                        dataType
                      }
                    }
                  }
                }
              }
            }
            """
            variables = {'org': owner, 'number': project_number}
            result = self._make_graphql_request(query, variables)
            
            if result and 'organization' in result and result['organization']:
                project = result['organization']['projectV2']
            else:
                return None, {}, ""
        
        else:  # user
            query = """
            query($user: String!, $number: Int!) {
              user(login: $user) {
                projectV2(number: $number) {
                  id
                  title
                  shortDescription
                  url
                  fields(first: 100) {
                    nodes {
                      ... on ProjectV2FieldCommon {
                        id
                        name
                        dataType
                      }
                      ... on ProjectV2SingleSelectField {
                        id
                        name
                        dataType
                        options {
                          id
                          name
                        }
                      }
                      ... on ProjectV2Field {
                        id
                        name
                        dataType
                      }
                    }
                  }
                }
              }
            }
            """
            variables = {'user': owner, 'number': project_number}
            result = self._make_graphql_request(query, variables)
            
            if result and 'user' in result and result['user']:
                project = result['user']['projectV2']
            else:
                return None, {}, ""
        
        if not project:
            return None, {}, ""
        
        # Map fields and options
        fields = {}
        for field in project.get('fields', {}).get('nodes', []):
            if isinstance(field, dict) and 'name' in field:
                fields[field['name']] = field
                if 'options' in field:
                    field['options_by_name'] = {
                        opt['name']: opt['id'] 
                        for opt in field['options']
                    }
        
        return project['id'], fields, project['title']
    
    def get_all_project_items(self, owner: str, project_number: int, owner_type: str) -> List[Dict[str, Any]]:
        """Get all items from source project."""
        if owner_type == 'organization':
            query = """
            query($org: String!, $number: Int!, $cursor: String) {
              organization(login: $org) {
                projectV2(number: $number) {
                  items(first: 100, after: $cursor) {
                    nodes {
                      id
                      type
                      createdAt
                      updatedAt
                      content {
                        ... on Issue {
                          title
                          body
                          assignees(first: 10) {
                            nodes {
                              login
                            }
                          }
                          labels(first: 50) {
                            nodes {
                              name
                              color
                              description
                            }
                          }
                        }
                        ... on PullRequest {
                          title
                          body
                          assignees(first: 10) {
                            nodes {
                              login
                            }
                          }
                          labels(first: 50) {
                            nodes {
                              name
                              color
                              description
                            }
                          }
                        }
                        ... on DraftIssue {
                          title
                          body
                          assignees(first: 10) {
                            nodes {
                              login
                            }
                          }
                        }
                      }
                      fieldValues(first: 100) {
                        nodes {
                          ... on ProjectV2ItemFieldTextValue {
                            text
                            field {
                              ... on ProjectV2Field {
                                name
                              }
                            }
                          }
                          ... on ProjectV2ItemFieldNumberValue {
                            number
                            field {
                              ... on ProjectV2Field {
                                name
                              }
                            }
                          }
                          ... on ProjectV2ItemFieldDateValue {
                            date
                            field {
                              ... on ProjectV2Field {
                                name
                              }
                            }
                          }
                          ... on ProjectV2ItemFieldSingleSelectValue {
                            name
                            color
                            field {
                              ... on ProjectV2SingleSelectField {
                                name
                              }
                            }
                          }
                        }
                      }
                    }
                    pageInfo {
                      hasNextPage
                      endCursor
                    }
                  }
                }
              }
            }
            """
            variables = {'org': owner, 'number': project_number}
        else:  # user
            query = """
            query($user: String!, $number: Int!, $cursor: String) {
              user(login: $user) {
                projectV2(number: $number) {
                  items(first: 100, after: $cursor) {
                    nodes {
                      id
                      type
                      createdAt
                      updatedAt
                      content {
                        ... on Issue {
                          title
                          body
                          assignees(first: 10) {
                            nodes {
                              login
                            }
                          }
                          labels(first: 50) {
                            nodes {
                              name
                              color
                              description
                            }
                          }
                        }
                        ... on PullRequest {
                          title
                          body
                          assignees(first: 10) {
                            nodes {
                              login
                            }
                          }
                          labels(first: 50) {
                            nodes {
                              name
                              color
                              description
                            }
                          }
                        }
                        ... on DraftIssue {
                          title
                          body
                          assignees(first: 10) {
                            nodes {
                              login
                            }
                          }
                        }
                      }
                      fieldValues(first: 100) {
                        nodes {
                          ... on ProjectV2ItemFieldTextValue {
                            text
                            field {
                              ... on ProjectV2Field {
                                name
                              }
                            }
                          }
                          ... on ProjectV2ItemFieldNumberValue {
                            number
                            field {
                              ... on ProjectV2Field {
                                name
                              }
                            }
                          }
                          ... on ProjectV2ItemFieldDateValue {
                            date
                            field {
                              ... on ProjectV2Field {
                                name
                              }
                            }
                          }
                          ... on ProjectV2ItemFieldSingleSelectValue {
                            name
                            color
                            field {
                              ... on ProjectV2SingleSelectField {
                                name
                              }
                            }
                          }
                        }
                      }
                    }
                    pageInfo {
                      hasNextPage
                      endCursor
                    }
                  }
                }
              }
            }
            """
            variables = {'user': owner, 'number': project_number}
        
        all_items = []
        cursor = None
        
        while True:
            if cursor:
                variables['cursor'] = cursor
                
            result = self._make_graphql_request(query, variables)
            
            if not result:
                break
                
            if owner_type == 'organization':
                items_data = result.get('organization', {}).get('projectV2', {}).get('items', {})
            else:
                items_data = result.get('user', {}).get('projectV2', {}).get('items', {})
            
            if not items_data:
                break
                
            all_items.extend(items_data['nodes'])
            
            if not items_data['pageInfo']['hasNextPage']:
                break
                
            cursor = items_data['pageInfo']['endCursor']
        
        return all_items
    
    def clear_project(self, owner: str, project_number: int, owner_type: str) -> bool:
        """Clear all items from destination project."""
        project_id, _, _ = self.get_project_info(owner, project_number, owner_type)
        if not project_id:
            return False
        
        # Get items to delete
        items = self.get_all_project_items(owner, project_number, owner_type)
        if not items:
            print("✅ Destination project is already empty!")
            return True
        
        print(f"🗑️  Clearing {len(items)} items from destination project...")
        
        delete_query = """
        mutation($projectId: ID!, $itemId: ID!) {
          deleteProjectV2Item(input: {
            projectId: $projectId
            itemId: $itemId
          }) {
            deletedItemId
          }
        }
        """
        
        deleted_count = 0
        for i, item in enumerate(items, 1):
            result = self._make_graphql_request(delete_query, {
                'projectId': project_id,
                'itemId': item['id']
            })
            
            if result and 'deleteProjectV2Item' in result:
                deleted_count += 1
            
            if i % 10 == 0:
                print(f"   🗑️  Cleared {i}/{len(items)}...")
            
            time.sleep(0.1)
        
        print(f"✅ Project cleared! Removed: {deleted_count}")
        return True
    
    def create_draft_issue(self, project_id: str, title: str, body: str, assignees: List[str], labels: List[Dict[str, str]]) -> Optional[Dict[str, Any]]:
        """Create draft issue with assignees and labels."""
        
        # Get assignee IDs
        assignee_ids = []
        for username in assignees:
            user_id = self.get_user_id(username)
            if user_id:
                assignee_ids.append(user_id)
        
        # Add labels to body (since draft issues don't support labels directly)
        enhanced_body = body
        if labels:
            label_text = "\n\n**Original Labels:**\n"
            for label in labels:
                label_text += f"- `{label['name']}`"
                if label.get('description'):
                    label_text += f" - {label['description']}"
                label_text += "\n"
            enhanced_body = body + label_text
        
        query = """
        mutation($projectId: ID!, $title: String!, $body: String!, $assigneeIds: [ID!]) {
          addProjectV2DraftIssue(input: {
            projectId: $projectId
            title: $title
            body: $body
            assigneeIds: $assigneeIds
          }) {
            projectItem {
              id
              type
              content {
                ... on DraftIssue {
                  id
                  title
                  assignees(first: 10) {
                    nodes {
                      login
                    }
                  }
                }
              }
            }
          }
        }
        """
        
        result = self._make_graphql_request(query, {
            'projectId': project_id,
            'title': title,
            'body': enhanced_body,
            'assigneeIds': assignee_ids
        })
        
        if result and 'addProjectV2DraftIssue' in result:
            return result['addProjectV2DraftIssue']['projectItem']
        
        return None
    
    def update_field_value(self, project_id: str, item_id: str, field_id: str, field_type: str, value: Any) -> bool:
        """Update project field value."""
        
        if field_type == 'SINGLE_SELECT':
            query = """
            mutation($projectId: ID!, $itemId: ID!, $fieldId: ID!, $optionId: String!) {
              updateProjectV2ItemFieldValue(input: {
                projectId: $projectId
                itemId: $itemId
                fieldId: $fieldId
                value: { singleSelectOptionId: $optionId }
              }) {
                projectV2Item { id }
              }
            }
            """
            variables = {
                'projectId': project_id,
                'itemId': item_id,
                'fieldId': field_id,
                'optionId': value
            }
        
        elif field_type == 'TEXT':
            query = """
            mutation($projectId: ID!, $itemId: ID!, $fieldId: ID!, $text: String!) {
              updateProjectV2ItemFieldValue(input: {
                projectId: $projectId
                itemId: $itemId
                fieldId: $fieldId
                value: { text: $text }
              }) {
                projectV2Item { id }
              }
            }
            """
            variables = {
                'projectId': project_id,
                'itemId': item_id,
                'fieldId': field_id,
                'text': value
            }
        
        elif field_type == 'NUMBER':
            query = """
            mutation($projectId: ID!, $itemId: ID!, $fieldId: ID!, $number: Float!) {
              updateProjectV2ItemFieldValue(input: {
                projectId: $projectId
                itemId: $itemId
                fieldId: $fieldId
                value: { number: $number }
              }) {
                projectV2Item { id }
              }
            }
            """
            variables = {
                'projectId': project_id,
                'itemId': item_id,
                'fieldId': field_id,
                'number': float(value)
            }
        
        elif field_type == 'DATE':
            query = """
            mutation($projectId: ID!, $itemId: ID!, $fieldId: ID!, $date: Date!) {
              updateProjectV2ItemFieldValue(input: {
                projectId: $projectId
                itemId: $itemId
                fieldId: $fieldId
                value: { date: $date }
              }) {
                projectV2Item { id }
              }
            }
            """
            variables = {
                'projectId': project_id,
                'itemId': item_id,
                'fieldId': field_id,
                'date': value
            }
        else:
            return False
        
        result = self._make_graphql_request(query, variables)
        return bool(result and 'updateProjectV2ItemFieldValue' in result)
    
    def migrate_project(self, source_url: str, destination_url: str) -> bool:
        """Complete project migration."""
        
        print("🚀 GitHub Project Migration Starting...")
        print("=" * 60)
        
        # Parse URLs
        source_info = self.parse_project_url(source_url)
        dest_info = self.parse_project_url(destination_url)
        
        if not source_info:
            print("❌ Invalid source project URL!")
            return False
        
        if not dest_info:
            print("❌ Invalid destination project URL!")
            return False
        
        source_owner, source_number, source_type = source_info
        dest_owner, dest_number, dest_type = dest_info
        
        print(f"📤 Source: {source_owner}/{source_number} ({source_type})")
        print(f"📥 Destination: {dest_owner}/{dest_number} ({dest_type})")
        
        # Step 1: Get source project info
        print(f"\n🔍 STEP 1: Connecting to source project...")
        source_id, source_fields, source_title = self.get_project_info(source_owner, source_number, source_type)
        if not source_id:
            print("❌ Source project not found!")
            return False
        
        print(f"✅ Source project: {source_title}")
        
        # Step 2: Get destination project info
        print(f"\n🎯 STEP 2: Connecting to destination project...")
        dest_id, dest_fields, dest_title = self.get_project_info(dest_owner, dest_number, dest_type)
        if not dest_id:
            print("❌ Destination project not found!")
            return False
        
        print(f"✅ Destination project: {dest_title}")
        print(f"📋 Available fields: {len(dest_fields)}")
        
        # Step 3: Get source items
        print(f"\n📥 STEP 3: Loading source items...")
        source_items = self.get_all_project_items(source_owner, source_number, source_type)
        if not source_items:
            print("❌ No items found in source project!")
            return False
        
        print(f"✅ Found {len(source_items)} items to migrate")
        
        # Step 4: Clear destination
        print(f"\n🗑️  STEP 4: Clearing destination project...")
        if not self.clear_project(dest_owner, dest_number, dest_type):
            print("❌ Failed to clear destination project!")
            return False
        
        # Step 5: Migrate items
        print(f"\n📋 STEP 5: Migrating {len(source_items)} items...")
        print("=" * 60)
        
        success_count = 0
        failed_count = 0
        
        for i, item in enumerate(reversed(source_items), 1):
            content = item.get('content', {})
            field_values = item.get('fieldValues', {}).get('nodes', [])
            
            title = content.get('title', f'Item {i}')
            body = content.get('body', '')
            
            # Extract assignees
            assignees = []
            if 'assignees' in content and 'nodes' in content['assignees']:
                assignees = [
                    node.get('login') 
                    for node in content['assignees']['nodes'] 
                    if node.get('login')
                ]
            
            # Extract labels
            labels = []
            if 'labels' in content and 'nodes' in content['labels']:
                labels = [
                    {
                        'name': node.get('name', ''),
                        'color': node.get('color', ''),
                        'description': node.get('description', '')
                    }
                    for node in content['labels']['nodes']
                    if node.get('name')
                ]
            
            print(f"📝 [{i:2d}/{len(source_items)}] {title}")
            if assignees:
                print(f"    👥 Assignees: {', '.join(assignees)}")
            if labels:
                print(f"    🏷️  Labels: {', '.join([l['name'] for l in labels])}")
            
            # Create item
            new_item = self.create_draft_issue(dest_id, title, body, assignees, labels)
            
            if not new_item:
                print(f"    ❌ FAILED to create")
                failed_count += 1
                continue
            
            # Migrate custom fields
            fields_updated = 0
            for field_value in field_values:
                if not isinstance(field_value, dict) or 'field' not in field_value:
                    continue
                
                field = field_value.get('field', {})
                field_name = field.get('name', '')
                
                if not field_name or field_name in ['Title', 'Assignees']:
                    continue
                
                dest_field = dest_fields.get(field_name)
                if not dest_field:
                    continue
                
                field_id = dest_field['id']
                data_type = dest_field.get('dataType', '').upper()
                
                success = False
                
                if data_type == 'SINGLE_SELECT':
                    option_name = field_value.get('name', '')
                    option_id = dest_field.get('options_by_name', {}).get(option_name)
                    if option_id:
                        success = self.update_field_value(
                            dest_id, new_item['id'], field_id, 'SINGLE_SELECT', option_id
                        )
                
                elif data_type == 'TEXT':
                    text_value = field_value.get('text', '')
                    if text_value:
                        success = self.update_field_value(
                            dest_id, new_item['id'], field_id, 'TEXT', text_value
                        )
                
                elif data_type == 'NUMBER':
                    number_value = field_value.get('number')
                    if number_value is not None:
                        success = self.update_field_value(
                            dest_id, new_item['id'], field_id, 'NUMBER', number_value
                        )
                
                elif data_type == 'DATE':
                    date_value = field_value.get('date')
                    if date_value:
                        success = self.update_field_value(
                            dest_id, new_item['id'], field_id, 'DATE', date_value
                        )
                
                if success:
                    fields_updated += 1
            
            print(f"    ✅ Created! Fields: {fields_updated}")
            success_count += 1
            
            # Pause between items
            time.sleep(0.5)
        
        # Final summary
        print("\n" + "=" * 60)
        print(f"🎉 MIGRATION COMPLETED!")
        print(f"✅ Success: {success_count}")
        print(f"❌ Failed: {failed_count}")
        print(f"📋 Total: {len(source_items)}")
        print(f"🎯 Destination: {destination_url}")
        print("=" * 60)
        
        return success_count > 0


def show_instructions():
    """Show usage instructions."""
    print("🚀 GitHub Project Migrator")
    print("=" * 50)
    print()
    print("📋 What this tool does:")
    print("   • Clones ALL items from a GitHub Project")
    print("   • Migrates to another GitHub Project")
    print("   • Preserves assignees, labels, and custom fields")
    print("   • Supports both Organization and User projects")
    print()
    print("⚠️  IMPORTANT REQUIREMENTS:")
    print("   • Both projects must use the SAME TEMPLATE")
    print("   • Projects must have the same custom fields")
    print("   • You need write access to both projects")
    print("   • GitHub token needs these permissions:")
    print("     - repo (full repository access)")
    print("     - read:org (read organization)")
    print("     - read:project (read projects)")
    print()
    print("🔗 Supported URL formats:")
    print("   • Organization: https://github.com/orgs/ORGNAME/projects/NUMBER")
    print("   • User: https://github.com/users/USERNAME/projects/NUMBER")
    print()
    print("📝 How to get a GitHub token:")
    print("   1. Go to https://github.com/settings/tokens")
    print("   2. Click 'Generate new token (classic)'")
    print("   3. Select permissions: repo, read:org, read:project")
    print("   4. Copy the generated token")
    print()
    print("=" * 50)
    print()


def get_user_inputs():
    """Get user inputs for migration."""
    
    # GitHub Token
    print("🔑 GitHub Token:")
    token = input("Enter your GitHub personal access token: ").strip()
    if not token:
        print("❌ Token is required!")
        return None
    
    print()
    
    # Source URL
    print("📤 Source Project (to copy FROM):")
    source_url = input("Enter source project URL: ").strip()
    if not source_url:
        print("❌ Source URL is required!")
        return None
    
    print()
    
    # Destination URL
    print("📥 Destination Project (to copy TO):")
    destination_url = input("Enter destination project URL: ").strip()
    if not destination_url:
        print("❌ Destination URL is required!")
        return None
    
    print()
    
    # Confirmation
    print("🔍 Migration Summary:")
    print(f"   📤 FROM: {source_url}")
    print(f"   📥 TO:   {destination_url}")
    print()
    
    confirm = input("❓ Continue with migration? (yes/no): ").strip().lower()
    if confirm not in ['yes', 'y']:
        print("❌ Migration cancelled.")
        return None
    
    return {
        'token': token,
        'source_url': source_url,
        'destination_url': destination_url
    }


def main():
    """Main function."""
    
    # Show instructions
    show_instructions()
    
    # Get user inputs
    inputs = get_user_inputs()
    if not inputs:
        return 1
    
    try:
        # Create migrator and run migration
        migrator = GitHubProjectMigrator(inputs['token'])
        
        success = migrator.migrate_project(
            inputs['source_url'], 
            inputs['destination_url']
        )
        
        if success:
            print("\n🎉 Migration completed successfully!")
            return 0
        else:
            print("\n❌ Migration failed!")
            return 1
            
    except KeyboardInterrupt:
        print("\n\n❌ Migration cancelled by user.")
        return 1
    except Exception as e:
        print(f"\n❌ Unexpected error: {e}")
        return 1


if __name__ == "__main__":
    exit(main())