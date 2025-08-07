# edgeLambda/lambda_function.py
# This function acts as the Edge Node. It's triggered by API Gateway.

import json
import boto3
import random
import time
import os
import uuid

# Initialize AWS clients
s3_client = boto3.client('s3')
lambda_client = boto3.client('lambda')

# Environment variables that you will set in the Lambda configuration
S3_BUCKET_NAME = os.environ.get('S3_BUCKET_NAME', 'fog-project-logs')
CLOUD_LAMBDA_NAME = os.environ.get('CLOUD_LAMBDA_NAME', 'cloudLambda')

def lambda_handler(event, context):
    """
    Receives a task segment, decides whether to process locally or offload,
    and logs the result to S3.
    """
    try:
        # 1. Parse the incoming task segment from the IoT device (Flask App)
        body = json.loads(event.get('body', '{}'))
        segment_id = body.get('segment_id', f"task_{uuid.uuid4().hex[:8]}")
        task_complexity = body.get('complexity', random.randint(100, 1000))

        # 2. Simulate Edge device logic: Decide whether to offload
        # Simple logic: offload if the task is too complex (e.g., > 700)
        offload_to_cloud = task_complexity > 700

        log_data = {
            "segment_id": segment_id,
            "timestamp": time.time(),
        }

        if offload_to_cloud:
            # 3a. Offload to Cloud Lambda
            log_data['location'] = 'Cloud'
            log_data['energy_consumed'] = 0.5  # Lower energy for powerful cloud servers
            
            # Invoke the Cloud Lambda function asynchronously
            lambda_client.invoke(
                FunctionName=CLOUD_LAMBDA_NAME,
                InvocationType='Event',  # Asynchronous invocation
                Payload=json.dumps({'segment_id': segment_id, 'energy': log_data['energy_consumed']})
            )
        else:
            # 3b. Process "locally" on the Edge
            log_data['location'] = 'Edge'
            log_data['energy_consumed'] = 1.0 # Higher energy for less efficient edge devices
            # Simulate processing time on edge
            time.sleep(0.1) 
        
        # 4. Log the decision and metadata to S3
        log_key = f"log_{log_data['segment_id']}_{int(log_data['timestamp'])}.json"
        s3_client.put_object(
            Bucket=S3_BUCKET_NAME,
            Key=log_key,
            Body=json.dumps(log_data),
            ContentType='application/json'
        )

        return {
            'statusCode': 200,
            'headers': {'Access-Control-Allow-Origin': '*'},
            'body': json.dumps({
                'message': 'Segment processed or offloaded successfully',
                'decision': log_data
            })
        }

    except Exception as e:
        print(f"Error: {e}")
        return {'statusCode': 500, 'body': json.dumps({'error': str(e)})}
