// Switch ACTIVE_ENV between "primary" and "backup"
const ACTIVE_ENV = "primary";

const ENVIRONMENTS = {
  primary: {
    apiBaseUrl: "https://<PRIMARY_API_ID>.execute-api.us-east-1.amazonaws.com/prod",
    cognitoRegion: "us-east-1",
    cognitoUserPoolId: "<PRIMARY_USER_POOL_ID>",
    cognitoClientId: "<PRIMARY_CLIENT_ID>",
  },
  backup: {
    apiBaseUrl: "https://<BACKUP_API_ID>.execute-api.us-east-1.amazonaws.com/prod",
    cognitoRegion: "us-east-1",
    cognitoUserPoolId: "<BACKUP_USER_POOL_ID>",
    cognitoClientId: "<BACKUP_CLIENT_ID>",
  },
};

export const CONFIG = ENVIRONMENTS[ACTIVE_ENV];
