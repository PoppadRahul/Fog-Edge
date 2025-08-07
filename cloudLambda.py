# cloudLambda/lambda_function.py
# This function handles tasks offloaded from the Edge.

import json
import boto3
import time
import os

s3_client = boto3.client('s3')
S3_BUCKET_NAME = os.environ.get('S3_BUCKET_NAME', 'fog-project-logs')

def lambda_handler(event, context):
    """
    Receives an offloaded task, "processes" it, and logs the completion to S3.
    """
    try:
        segment_id = event.get('segment_id', 'unknown_segment')
        energy = event.get('energy', 0.5)

        # Simulate heavy cloud processing
        time.sleep(0.2) 

        log_data = {
            "segment_id": segment_id,
            "location": "Cloud",
            "timestamp": time.time(),
            "energy_consumed": energy,
            "status": "processed_in_cloud"
        }
        
        # Log completion to S3
        log_key = f"log_{segment_id}_cloud_{int(log_data['timestamp'])}.json"
        s3_client.put_object(
            Bucket=S3_BUCKET_NAME,
            Key=log_key,
            Body=json.dumps(log_data),
            ContentType='application/json'
        )

        return {'statusCode': 200, 'body': json.dumps('Cloud processing complete')}

    except Exception as e:
        print(f"Error in Cloud Lambda: {e}")
        return {'statusCode': 500, 'body': json.dumps({'error': str(e)})}
