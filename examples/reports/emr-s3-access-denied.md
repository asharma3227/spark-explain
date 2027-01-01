## spark-explain: Access denied by S3 (403)

**Root cause:** `com.amazonaws.services.s3.model.AmazonS3Exception: Forbidden (Service: Amazon S3; Status Code: 403; Error Code: 403 Forbidden; Request ID: 7QX9D1Z3M5K8P2R4; Proxy: null)`  
at `examples/logs/emr-s3-access-denied.log:13`  
via `AccessDeniedException` → `AmazonS3Exception`

<details><summary>Top frames</summary>

```text
com.amazonaws.http.AmazonHttpClient$RequestExecutor.handleErrorResponse(AmazonHttpClient.java:1879)
com.amazonaws.services.s3.AmazonS3Client.getObjectMetadata(AmazonS3Client.java:1372)
```

</details>

### SPK-ENV-003: Access denied by S3 (403)

_Category: permissions_

S3 refused the request with 403 Access Denied when reading or writing s3a://acme-finance-exports/exports/invoices/_temporary/0/part-00000.parquet. The credentials the job used are valid but are not allowed to do this operation on this bucket or prefix, or the object is encrypted with a KMS key they cannot use.

**Likely causes**

- The IAM role or user used by the cluster lacks s3:GetObject, s3:PutObject, s3:ListBucket or s3:DeleteObject for this bucket and prefix.
- The bucket policy, an S3 access point policy or a VPC endpoint policy denies the request.
- The objects are encrypted with SSE-KMS and the role is not allowed to use the key (kms:Decrypt, kms:GenerateDataKey).
- A different credentials provider than expected is picked up (fs.s3a.aws.credentials.provider, environment variables, instance profile).

**What to try**

1. Check which identity the job uses (the instance profile or the role in fs.s3a.assumed.role.arn) and test the same call with the AWS CLI using that role.
2. Grant the missing S3 actions on both the bucket (for listing) and the object prefix, and kms:Decrypt / kms:GenerateDataKey on the KMS key if the bucket uses SSE-KMS.
3. Look for explicit Deny statements in the bucket policy, access point and VPC endpoint policies.
4. Writing to another account's bucket may need the bucket-owner-full-control ACL or bucket owner enforced settings.

**Read more:** [hadoop.apache.org/…/troubleshooting_s3a.html](https://hadoop.apache.org/docs/stable/hadoop-aws/tools/hadoop-aws/troubleshooting_s3a.html) · [docs.aws.amazon.com/…/troubleshoot-403-errors.html](https://docs.aws.amazon.com/AmazonS3/latest/userguide/troubleshoot-403-errors.html)

### Other findings

| Finding | Where | Known issue |
| --- | --- | --- |
| Exit code 15 | `examples/logs/emr-s3-access-denied.log:17` |  |

<sub>spark-explain 0.3.0 · `examples/logs/emr-s3-access-denied.log` · 17 lines</sub>
