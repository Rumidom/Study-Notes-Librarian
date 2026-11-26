## Loops in the C Language

### For loop

The main parts of a for loop are:

**Initialization:** Sets the initial value of the loop variable.   
**Condition:** Determines whether the loop should continue executing.   
**Update:** Changes the loop variable after each iteration.   
**Body:** Contains the statements to be executed repeatedly.   

```c
for (initialization; condition; update) {
    // Body of loop
}
```

example:

```c
#include <stdio.h>
int main() {
    for (int i = 0; i < 3; i++) {
        printf("Hello world\n");
    }
    return 0;
}
```

### While Loop

A while loop is a entry-controlled loop. meaning that the condition is checked before entering the body of the loop.
```c
while (condition) {
    // Body of loop
}
```
example:
```c
#include <stdio.h>
int main() {
    
  // Initialization expression
  int i = 0; 
 
  // Test expression
  while(i <= 5) {
    printf("%d ", i + 1);   
    
    // update expression
    i++;
  } 
  
  return 0;
}
```

### do-while Loop

Similarly to a while loop a do-while loop repeats the body of the loop until a condition is met. however the condition checking is done after the code block is executed.
 
```c
do {
    // Body of loop
}while (condition);
```

```
#include <stdio.h>
 
int main() {
    
  // Initialization expression
  int i = 0; 
  
  do {
    // loop body
    printf( "%d ", i);   
 
    // Update expression
    i++;
    
    // Condition to check
  }  while (i <= 10);   
  
  return 0;
}
```

sources:
https://www.geeksforgeeks.org/c/c-loops/
