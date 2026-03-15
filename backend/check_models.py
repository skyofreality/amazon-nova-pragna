"""
Check available Bedrock models in Innovation Sandbox
"""
import boto3
import os
from dotenv import load_dotenv

# Load environment
load_dotenv()

def get_boto_credentials():
    """Get credentials with session token"""
    creds = {
        'aws_access_key_id': os.getenv('AWS_ACCESS_KEY_ID'),
        'aws_secret_access_key': os.getenv('AWS_SECRET_ACCESS_KEY')
    }
    
    session_token = os.getenv('AWS_SESSION_TOKEN')
    if session_token:
        creds['aws_session_token'] = session_token
    
    return creds

print("=" * 80)
print("CHECKING AVAILABLE BEDROCK MODELS")
print("=" * 80)

# Get credentials
creds = get_boto_credentials()
region = os.getenv('BEDROCK_REGION', 'us-east-1')

print(f"\n✓ Region: {region}")
print(f"✓ Access Key: {creds['aws_access_key_id'][:20]}...")
print(f"✓ Session Token: {'Yes' if 'aws_session_token' in creds else 'No'}")

# Create Bedrock client
bedrock_client = boto3.client(
    'bedrock',
    region_name=region,
    **creds
)

print("\n" + "=" * 80)
print("LISTING ALL AVAILABLE FOUNDATION MODELS")
print("=" * 80)

try:
    response = bedrock_client.list_foundation_models()
    
    models = response.get('modelSummaries', [])
    
    print(f"\n✓ Found {len(models)} total models\n")
    
    # Filter Nova models
    nova_models = [m for m in models if 'nova' in m.get('modelId', '').lower()]
    
    if nova_models:
        print("=" * 80)
        print("NOVA MODELS AVAILABLE:")
        print("=" * 80)
        for model in nova_models:
            model_id = model.get('modelId', 'Unknown')
            model_name = model.get('modelName', 'Unknown')
            provider = model.get('providerName', 'Unknown')
            
            # Check if it's Nova Act
            is_act = 'act' in model_id.lower()
            marker = "← NOVA ACT!" if is_act else ""
            
            print(f"\n✓ {model_id} {marker}")
            print(f"  Name: {model_name}")
            print(f"  Provider: {provider}")
            
            # Check modalities
            input_modalities = model.get('inputModalities', [])
            output_modalities = model.get('outputModalities', [])
            print(f"  Input: {', '.join(input_modalities)}")
            print(f"  Output: {', '.join(output_modalities)}")
    else:
        print("\n⚠️  NO NOVA MODELS FOUND")
        print("\nShowing first 10 available models:")
        for model in models[:10]:
            print(f"  - {model.get('modelId', 'Unknown')}")
    
    print("\n" + "=" * 80)
    
    # Try to test Nova Act specifically
    print("\nTESTING NOVA ACT MODEL ACCESS:")
    print("=" * 80)
    
    nova_act_ids = [
        'amazon.nova-act-v1:0',
        'amazon.nova-act-v2:0',
        'amazon.nova-act',
        'us.amazon.nova-act-v1:0'
    ]
    
    bedrock_runtime = boto3.client(
        'bedrock-runtime',
        region_name=region,
        **creds
    )
    
    for model_id in nova_act_ids:
        print(f"\nTrying: {model_id}")
        try:
            response = bedrock_runtime.converse(
                modelId=model_id,
                messages=[{"role": "user", "content": [{"text": "Hello"}]}],
                inferenceConfig={"maxTokens": 10}
            )
            print(f"  ✓ SUCCESS! Model {model_id} is accessible!")
            break
        except Exception as e:
            error_msg = str(e)
            if "ValidationException" in error_msg:
                print(f"  ✗ Not available (invalid identifier)")
            elif "AccessDeniedException" in error_msg:
                print(f"  ✗ Access denied (may need model access request)")
            else:
                print(f"  ✗ Error: {error_msg[:100]}")
    
except Exception as e:
    print(f"\n❌ ERROR: {e}")
    print("\nPossible causes:")
    print("  1. Bedrock service not available in us-east-1")
    print("  2. Innovation Sandbox doesn't have Bedrock enabled")
    print("  3. Credentials expired (session tokens last 1-12 hours)")

print("\n" + "=" * 80)
print("RECOMMENDATION:")
print("=" * 80)
print("""
If Nova Act is NOT available:
1. Check AWS Innovation Sandbox docs for Nova Act access
2. Contact hackathon organizers about enabling Nova Act
3. Try different region (us-west-2 often has newer models)
4. Request model access through AWS Bedrock console

Note: Nova Act is still in PREVIEW and may require:
- Explicit opt-in through AWS console
- Waitlist approval
- Different AWS account tier
""")
