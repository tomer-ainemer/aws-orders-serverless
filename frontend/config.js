// Switch ACTIVE_ENV between "primary" and "backup"
const ACTIVE_ENV = "primary";

const ENVIRONMENTS = {
  primary: {
    apiBaseUrl: "https://dzv7c0qa49.execute-api.us-east-1.amazonaws.com/prod",
    cognitoRegion: "us-east-1",
    cognitoUserPoolId: "us-east-1_fR8YE7VrS",
    cognitoClientId: "4l4lktu5311le8uo1g7qdivt72",
  },
  backup: {
    apiBaseUrl: "https://6rqjqsvtra.execute-api.us-east-1.amazonaws.com/prod",
    cognitoRegion: "us-east-1",
    cognitoUserPoolId: "us-east-1_dRZIjW66a",
    cognitoClientId: "4lng45c09gqogdn5igv5gmlq3m",
  },
};

export const CONFIG = ENVIRONMENTS[ACTIVE_ENV];
